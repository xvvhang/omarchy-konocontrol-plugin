import QtQuick
import qs.Commons
import qs.Ui

// Passive view over the existing native indicator instances owned by
// omarchy.indicators. State, probes, and actions remain owned by Omarchy.
Item {
  id: root
  property var bar: null
  property var nativeIndicators: null
  property color foreground: Color.foreground
  readonly property var resolvedBar: bar || (nativeIndicators ? nativeIndicators.bar : null)
  readonly property var indicatorEntries: nativeIndicators && nativeIndicators.indicatorEntries ? nativeIndicators.indicatorEntries : []
  readonly property int indicatorCount: icons.count
  property var nativeItems: ({})
  property int syncAttempts: 0
  readonly property bool missingNativeIndicators: {
    if (!nativeIndicators) return false
    for (var i = 0; i < indicatorEntries.length; i++) {
      var id = entryId(indicatorEntries[i])
      if (id !== "" && !nativeItems[id]) return true
    }
    return false
  }
  implicitHeight: Style.space(44)

  function entryId(entry) {
    if (typeof entry === "string") return entry
    if (entry && typeof entry === "object" && entry.id !== undefined && entry.id !== null) {
      var id = String(entry.id)
      if (id !== "") return id
    }
    return ""
  }

  function collectNativeIndicators(rootItem) {
    var collected = {}
    if (!rootItem) return collected
    function walk(item) {
      if (!item) return
      if (typeof item.triggerPress === "function" && typeof item.moduleName === "string" && item.moduleName !== "") {
        var existing = collected[item.moduleName]
        if (!existing || (existing.indicatorBlock === "active" && item.indicatorBlock !== "active")) {
          collected[item.moduleName] = item
        }
        return
      }
      var children = item.children || []
      for (var i = 0; i < children.length; i++) walk(children[i])
    }
    walk(rootItem)
    return collected
  }

  function syncNativeIndicators() {
    var next = collectNativeIndicators(root.nativeIndicators)
    var prevKeys = Object.keys(root.nativeItems)
    var nextKeys = Object.keys(next)
    var changed = prevKeys.length !== nextKeys.length
    for (var i = 0; !changed && i < nextKeys.length; i++) {
      var key = nextKeys[i]
      if (root.nativeItems[key] !== next[key]) changed = true
    }
    if (changed) root.nativeItems = next
  }

  function scheduleSync() {
    root.syncAttempts = 0
    root.syncNativeIndicators()
    if (root.missingNativeIndicators) syncTimer.restart()
    else syncTimer.stop()
  }

  function actionRects() {
    var result = []
    for (var i = 0; i < icons.count; i++) {
      var cell = icons.itemAt(i)
      var item = cell ? cell.indicator : null
      if (!item) continue
      var point = item.mapToGlobal(0, 0)
      result.push({
        id: cell.indicatorId,
        active: item.active,
        x: point.x,
        y: point.y,
        width: item.width,
        height: item.height,
        tooltip: item.tooltipText,
        opacity: item.opacity,
        hovered: cell.hovered
      })
    }
    return result
  }

  Timer {
    id: syncTimer
    interval: 250
    repeat: true
    running: root.nativeIndicators !== null && root.missingNativeIndicators && root.syncAttempts < 12
    onTriggered: {
      root.syncAttempts += 1
      root.syncNativeIndicators()
    }
  }

  Connections {
    target: root.nativeIndicators
    ignoreUnknownSignals: true
    function onIndicatorEntriesChanged() { Qt.callLater(root.scheduleSync) }
    function onVerticalChanged() { Qt.callLater(root.scheduleSync) }
    function onActiveIndicatorIdsChanged() {
      if (root.missingNativeIndicators) root.syncNativeIndicators()
    }
  }

  Component.onCompleted: scheduleSync()
  onNativeIndicatorsChanged: scheduleSync()
  onVisibleChanged: if (visible) scheduleSync()
  Component.onDestruction: {
    syncTimer.stop()
    nativeItems = ({})
  }

  Row {
    anchors.fill: parent
    anchors.topMargin: Style.space(6)
    anchors.bottomMargin: Style.space(6)

    Repeater {
      id: icons
      // Follow native defaults/configuration from the existing native widget.
      model: root.indicatorEntries

      delegate: Item {
        id: cell
        required property var modelData
        readonly property string indicatorId: root.entryId(modelData)
        readonly property var nativeIndicator: root.nativeItems[indicatorId] || null
        readonly property var indicator: proxyButton
        readonly property bool hovered: cellHover.hovered
        width: icons.count > 0 ? parent.width / icons.count : 0
        height: parent.height

        HoverHandler { id: cellHover }

        BarIconButton {
          id: proxyButton
          anchors.fill: parent
          bar: root.resolvedBar
          foreground: root.foreground
          useActiveColor: false
          fontSize: Style.space(16)
          opticalSize: Style.space(20)
          fixedWidth: cell.width
          fixedHeight: cell.height
          keepSpace: true
          active: cell.nativeIndicator ? cell.nativeIndicator.active === true : false
          text: cell.nativeIndicator ? String(cell.nativeIndicator.text || "") : ""
          iconComponent: cell.nativeIndicator && "iconComponent" in cell.nativeIndicator ? cell.nativeIndicator.iconComponent : null
          labelText: cell.nativeIndicator && "labelText" in cell.nativeIndicator ? String(cell.nativeIndicator.labelText || "") : ""
          tooltipText: cell.nativeIndicator ? String(cell.nativeIndicator.tooltipText || "") : ""
          pressable: cell.nativeIndicator ? cell.nativeIndicator.pressable !== false : false
          interactive: cell.nativeIndicator !== null
          dimmed: !active
          opacity: !hasVisualContent ? 0 : (cellHover.hovered || active ? 1 : 0.45)
          onPressed: function(button) {
            var target = cell.nativeIndicator
            if (!target || typeof target.triggerPress !== "function") {
              root.syncNativeIndicators()
              target = root.nativeItems[cell.indicatorId] || null
            }
            if (target && typeof target.triggerPress === "function") target.triggerPress(button)
          }
        }
      }
    }
  }
}
