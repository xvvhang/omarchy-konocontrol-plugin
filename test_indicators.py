"""Regression tests for IndicatorStrip.qml passive view and lifecycle behavior."""

import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import time
import unittest

PLUGIN_DIR = Path(__file__).resolve().parent
SHELL_DIR = Path("/usr/share/omarchy/shell")


def make_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class IndicatorStripTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.qs_dir = self.root / "qs"
        self.qs_dir.mkdir()
        (self.qs_dir / "Commons").symlink_to(SHELL_DIR / "Commons")
        (self.qs_dir / "Ui").symlink_to(SHELL_DIR / "Ui")
        self.bin_dir = self.root / "bin"
        self.bin_dir.mkdir()
        self.shim_log = self.root / "shim.log"
        for name in (
            "omarchy-reminder",
            "omarchy-sudo-passwordless",
            "omarchy-capture-screenrecording",
        ):
            make_executable(
                self.bin_dir / name,
                f"#!/bin/sh\necho \"{name} $*\" >> \"{self.shim_log}\"\nexit 0\n",
            )
        self.runtime_dir = self.root / "runtime"
        self.runtime_dir.mkdir(mode=0o700)
        self.env = dict(
            os.environ,
            PATH=f"{self.bin_dir}:{os.environ.get('PATH', '')}",
            QT_QPA_PLATFORM="offscreen",
            QML_IMPORT_PATH=str(self.root),
            XDG_RUNTIME_DIR=str(self.runtime_dir),
        )
        self.env.pop("QT_QPA_PLATFORMTHEME", None)
        self.spawned = []

    def tearDown(self):
        for proc in self.spawned:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        self.tempdir.cleanup()

    def run_quickshell(self, name: str, qml_source: str, timeout: int = 12) -> str:
        path = self.root / name
        path.write_text(qml_source, encoding="utf-8")
        result = subprocess.run(
            ["quickshell", "--no-color", "--path", str(path)],
            env=self.env,
            capture_output=True,
            timeout=timeout,
        )
        output = (result.stdout + result.stderr).decode(errors="replace")
        self.assertEqual(result.returncode, 0, output)
        return output

    def test_static_no_duplicate_loaders_or_subprocesses(self):
        source = (PLUGIN_DIR / "IndicatorStrip.qml").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\bLoader\b", source))
        self.assertIsNone(re.search(r"setSource\s*\(", source))
        self.assertNotIn("plugins/bar/indicators/", source)
        self.assertIsNone(re.search(r"\bProcess\b", source))
        self.assertNotIn("StdioCollector", source)
        self.assertNotIn("execDetached", source)

    @unittest.skipUnless(
        shutil.which("quickshell") and (SHELL_DIR / "Ui").exists(),
        "Quickshell or Omarchy shell UI is not installed",
    )
    def test_passive_view_oversized_input_click_forwarding_and_zero_probes(self):
        large_tooltip = "Reminder: " + ("x" * 16384)
        qml = '''import QtQuick
import Quickshell
import "''' + PLUGIN_DIR.as_uri() + '''" as Plugin

ShellRoot {
  id: shellRoot
  property var clickedEvents: []
  property int refreshCalls: 0

  Item {
    id: mockBar
    property bool vertical: false
    property int barSize: 32
    property string fontFamily: "monospace"
    property color barForeground: "#ffffff"
    property color urgent: "#ff0000"
    property bool foregroundAnimationEnabled: false
    function registerClickTarget(t) {}
    function unregisterClickTarget(t) {}
    function showTooltip(t, text) {}
    function hideTooltip(t) {}
  }

  Item {
    id: mockNative
    property var bar: mockBar
    property bool vertical: false
    property var activeIndicatorIds: ["Reminder"]
    property var indicatorEntries: ["Reminder", { id: "NightLight" }]
    signal refreshRequested()
    function refresh() { shellRoot.refreshCalls += 1; refreshRequested() }
    function entrySettings(entry) { return ({}) }

    Item {
      id: activeBlock
      visible: true
      Item {
        property string moduleName: "Reminder"
        property string indicatorBlock: "active"
        property bool active: true
        property string text: "R-active"
        property string tooltipText: "active-clone"
        property bool pressable: true
        function triggerPress(button) { shellRoot.clickedEvents.push("active:" + button) }
      }
    }

    Item {
      id: inactiveArea
      visible: false
      Item {
        id: nativeReminder
        property string moduleName: "Reminder"
        property string indicatorBlock: "inactive"
        property bool active: false
        property string text: "R"
        property string tooltipText: "initial-reminder"
        property bool pressable: true
        function triggerPress(button) { shellRoot.clickedEvents.push("inactive-Reminder:" + button) }
      }
      Item {
        id: nativeNightLight
        property string moduleName: "NightLight"
        property string indicatorBlock: "inactive"
        property bool active: false
        property string text: "N"
        property string tooltipText: "night-light"
        property bool pressable: true
        function triggerPress(button) { shellRoot.clickedEvents.push("inactive-NightLight:" + button) }
      }
    }
  }

  Plugin.IndicatorStrip {
    id: strip
    width: 200
    height: 44
    bar: mockBar
    nativeIndicators: mockNative
  }

  Timer {
    id: verifyTimer
    interval: 100
    running: true
    onTriggered: {
      var rects = strip.actionRects()
      if (rects.length !== 2) {
        console.log("FAIL_RECT_COUNT:" + rects.length)
        Qt.quit()
        return
      }
      if (rects[0].id !== "Reminder" || rects[0].tooltip !== "initial-reminder" || rects[0].active !== false) {
        console.log("FAIL_INITIAL:" + JSON.stringify(rects[0]))
        Qt.quit()
        return
      }
      var huge = "''' + large_tooltip + '''"
      nativeReminder.active = true
      nativeReminder.tooltipText = huge
      mockNative.refresh()

      var updated = strip.actionRects()
      if (!updated[0].active || updated[0].tooltip.length !== huge.length) {
        console.log("FAIL_OVERSIZED:" + updated[0].active + ":" + updated[0].tooltip.length)
        Qt.quit()
        return
      }

      var rItem = strip.children[0].children[0].indicator
      rItem.triggerPress(Qt.LeftButton)
      if (shellRoot.clickedEvents.length !== 1 || shellRoot.clickedEvents[0] !== "inactive-Reminder:" + Qt.LeftButton) {
        console.log("FAIL_CLICK:" + JSON.stringify(shellRoot.clickedEvents))
        Qt.quit()
        return
      }
      console.log("PASSIVE_VIEW_OK")
      Qt.quit()
    }
  }
  Timer { interval: 5000; running: true; onTriggered: { console.log("TIMEOUT"); Qt.quit() } }
}
'''
        output = self.run_quickshell("passive_view.qml", qml)
        self.assertIn("PASSIVE_VIEW_OK", output, output)
        self.assertFalse(
            self.shim_log.exists(),
            f"Plugin spawned indicator shims unexpectedly: {self.shim_log.read_text() if self.shim_log.exists() else ''}",
        )

    @unittest.skipUnless(
        shutil.which("quickshell") and (SHELL_DIR / "Ui").exists(),
        "Quickshell or Omarchy shell UI is not installed",
    )
    def test_unload_during_withheld_reply_and_subsequent_refresh(self):
        host_service = subprocess.Popen(
            ["python3", "-c", "import time; time.sleep(30)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.spawned.append(host_service)

        started_file = self.root / "probe_started"
        release_file = self.root / "probe_release"
        probe_script = self.root / "native_probe.sh"
        make_executable(
            probe_script,
            f"""#!/bin/sh
echo "$$" > "{started_file}"
(
  while [ ! -f "{release_file}" ]; do
    sleep 0.05
  done
) &
child=$!
wait "$child"
echo '{{"count": 2, "tooltip": "After withheld reply"}}'
""",
        )

        qml = '''import QtQuick
import Quickshell
import Quickshell.Io
import "''' + PLUGIN_DIR.as_uri() + '''" as Plugin

ShellRoot {
  id: shellRoot
  property int step: 0
  property var clicks: []

  Item {
    id: mockBar
    property bool vertical: false
    property int barSize: 32
    property string fontFamily: "monospace"
    property color barForeground: "#ffffff"
    property color urgent: "#ff0000"
    property bool foregroundAnimationEnabled: false
    function registerClickTarget(t) {}
    function unregisterClickTarget(t) {}
    function showTooltip(t, text) {}
    function hideTooltip(t) {}
  }

  Item {
    id: mockNative
    property var bar: mockBar
    property bool vertical: false
    property var activeIndicatorIds: []
    property var indicatorEntries: ["Reminder"]
    signal refreshRequested()
    function refresh() {
      refreshRequested()
      if (!nativeProbe.running) nativeProbe.running = true
    }
    function entrySettings(entry) { return ({}) }

    Process {
      id: nativeProbe
      command: ["''' + str(probe_script) + '''"]
      running: true
      stdout: StdioCollector {
        waitForEnd: true
        onStreamFinished: {
          var parsed = JSON.parse(text)
          nativeReminder.active = parsed.count > 0
          nativeReminder.tooltipText = parsed.tooltip
          console.log("NATIVE_PROBE_REPLIED")
        }
      }
    }

    Item {
      visible: false
      Item {
        id: nativeReminder
        property string moduleName: "Reminder"
        property string indicatorBlock: "inactive"
        property bool active: false
        property string text: "R"
        property string tooltipText: "pending"
        property bool pressable: true
        function triggerPress(button) { shellRoot.clicks.push(button) }
      }
    }
  }

  Loader {
    id: stripLoader
    active: true
    sourceComponent: Component {
      Plugin.IndicatorStrip {
        width: 120
        height: 44
        bar: mockBar
        nativeIndicators: mockNative
      }
    }
  }

  Timer {
    interval: 50
    repeat: true
    running: true
    onTriggered: {
      if (shellRoot.step === 0) {
        if (stripLoader.item && stripLoader.item.actionRects().length === 1 && nativeProbe.running) {
          console.log("UNLOADING_WHILE_WITHHELD")
          stripLoader.active = false
          shellRoot.step = 1
        }
      } else if (shellRoot.step === 1) {
        if (!stripLoader.item) {
          console.log("STRIP_UNLOADED_SAFELY")
          shellRoot.step = 2
        }
      } else if (shellRoot.step === 2) {
        if (nativeReminder.active && nativeReminder.tooltipText === "After withheld reply") {
          stripLoader.active = true
          shellRoot.step = 3
        }
      } else if (shellRoot.step === 3) {
        if (stripLoader.item) {
          mockNative.refresh()
          var rects = stripLoader.item.actionRects()
          if (rects.length === 1 && rects[0].active === true && rects[0].tooltip === "After withheld reply") {
            stripLoader.item.children[0].children[0].indicator.triggerPress(Qt.LeftButton)
            if (shellRoot.clicks.length === 1) {
              console.log("RELOAD_AND_REFRESH_OK")
              Qt.quit()
            }
          }
        }
      }
    }
  }
  Timer { interval: 8000; running: true; onTriggered: { console.log("TIMEOUT_STEP_" + shellRoot.step); Qt.quit() } }
}
'''
        path = self.root / "unload_withheld.qml"
        path.write_text(qml, encoding="utf-8")
        proc = subprocess.Popen(
            ["quickshell", "--no-color", "--path", str(path)],
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.spawned.append(proc)

        # Wait until the mock native probe has started and is waiting on release_file,
        # then verify the intentional host service stays alive before releasing the reply.
        deadline = time.monotonic() + 6.0
        while not started_file.exists() and time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            time.sleep(0.05)
        self.assertTrue(started_file.exists(), "Mock native probe never started")
        # Give QML timer a moment to unload stripLoader while reply is withheld.
        time.sleep(0.25)
        self.assertIsNone(
            host_service.poll(),
            "Intentional long-lived host service must not be terminated",
        )
        release_file.write_text("go\n", encoding="utf-8")

        output, _ = proc.communicate(timeout=8)
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("UNLOADING_WHILE_WITHHELD", output, output)
        self.assertIn("STRIP_UNLOADED_SAFELY", output, output)
        self.assertIn("NATIVE_PROBE_REPLIED", output, output)
        self.assertIn("RELOAD_AND_REFRESH_OK", output, output)
        self.assertIsNone(host_service.poll())
        self.assertFalse(self.shim_log.exists())

    @unittest.skipUnless(
        shutil.which("quickshell") and (SHELL_DIR / "Ui").exists(),
        "Quickshell or Omarchy shell UI is not installed",
    )
    def test_tree_replacement_rebind_and_bounded_sync_timer(self):
        qml = '''import QtQuick
import Quickshell
import "''' + PLUGIN_DIR.as_uri() + '''" as Plugin

ShellRoot {
  id: shellRoot
  property var clicked: []

  Item {
    id: mockBar
    property bool vertical: false
    property int barSize: 32
    property string fontFamily: "monospace"
    property color barForeground: "#ffffff"
    property color urgent: "#ff0000"
    property bool foregroundAnimationEnabled: false
    function registerClickTarget(t) {}
    function unregisterClickTarget(t) {}
    function showTooltip(t, text) {}
    function hideTooltip(t) {}
  }

  Item {
    id: mockNative
    property var bar: mockBar
    property bool vertical: false
    property var activeIndicatorIds: []
    property var indicatorEntries: ["Reminder", "MissingIndicator"]
    function entrySettings(entry) { return ({}) }

    Loader {
      id: orientationTree
      sourceComponent: mockNative.vertical ? verticalComp : horizontalComp
    }

    Component {
      id: horizontalComp
      Item {
        Item {
          property string moduleName: "Reminder"
          property string indicatorBlock: "inactive"
          property bool active: false
          property string text: "H"
          property string tooltipText: "horizontal"
          property bool pressable: true
          function triggerPress(button) { shellRoot.clicked.push("H") }
        }
      }
    }

    Component {
      id: verticalComp
      Item {
        Item {
          property string moduleName: "Reminder"
          property string indicatorBlock: "inactive"
          property bool active: true
          property string text: "V"
          property string tooltipText: "vertical"
          property bool pressable: true
          function triggerPress(button) { shellRoot.clicked.push("V") }
        }
      }
    }
  }

  Plugin.IndicatorStrip {
    id: strip
    width: 160
    height: 44
    bar: mockBar
    nativeIndicators: mockNative
  }

  property int phase: 0
  Timer {
    interval: 100
    repeat: true
    running: true
    onTriggered: {
      if (shellRoot.phase === 0) {
        if (strip.actionRects()[0].tooltip === "horizontal") {
          mockNative.vertical = true
          shellRoot.phase = 1
        }
      } else if (shellRoot.phase === 1) {
        if (strip.actionRects()[0].tooltip === "vertical" && strip.actionRects()[0].active === true) {
          strip.children[0].children[0].indicator.triggerPress(Qt.LeftButton)
          shellRoot.phase = 2
        }
      } else if (shellRoot.phase === 2) {
        if (strip.syncAttempts >= 12) {
          if (shellRoot.clicked.join(",") === "V") {
            console.log("REBIND_AND_BOUNDED_TIMER_OK")
            Qt.quit()
          }
        }
      }
    }
  }
  Timer { interval: 6000; running: true; onTriggered: { console.log("TIMEOUT_PHASE_" + shellRoot.phase + "_ATTEMPTS_" + strip.syncAttempts); Qt.quit() } }
}
'''
        output = self.run_quickshell("rebind_bounded.qml", qml)
        self.assertIn("REBIND_AND_BOUNDED_TIMER_OK", output, output)


if __name__ == "__main__":
    unittest.main()
