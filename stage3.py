import sys, pathlib

root = pathlib.Path(sys.argv[1])


def once(s, old, new):
    n = s.count(old)
    if n != 1:
        sys.exit("ANCHOR PROBLEM (found %d times): %s" % (n, old))
    return s.replace(old, new)


def edit(rel, fn):
    p = root / rel
    p.write_text(fn(p.read_text(encoding="utf-8")), encoding="utf-8")
    print("edited", rel)


# ---------- new file: engine ----------
ENGINE = r'''import 'dart:math' as math;
import 'dart:ui' show Rect;

import 'package:google_mlkit_digital_ink_recognition/google_mlkit_digital_ink_recognition.dart'
    as mlkit;
import 'package:saber/components/canvas/_stroke.dart' as saber;

class BeautifyEngine {
  /// Recognize strokes into text. Throws on failure so we can see the error.
  static Future<String> recognize(
      List<saber.Stroke> strokes, String languageCode) async {
    final modelManager = mlkit.DigitalInkRecognizerModelManager();
    final isDownloaded = await modelManager.isModelDownloaded(languageCode);
    if (!isDownloaded) {
      await modelManager.downloadModel(languageCode, isWifiRequired: false);
    }
    final recognizer = mlkit.DigitalInkRecognizer(languageCode: languageCode);
    try {
      final ink = _toDigitalInk(strokes);
      final results = await recognizer.recognize(ink);
      return results.isEmpty ? '' : results.first.text;
    } finally {
      await recognizer.close();
    }
  }

  static mlkit.Ink _toDigitalInk(List<saber.Stroke> strokes) {
    final bounds = strokeBounds(strokes);
    final inkStrokes = <mlkit.Stroke>[];
    var timestamp = 0;
    for (final source in strokes) {
      if (source.points.isEmpty) continue;
      final points = <mlkit.StrokePoint>[];
      for (final point in source.points) {
        timestamp += 12;
        points.add(
          mlkit.StrokePoint(
            x: point.x - bounds.left,
            y: point.y - bounds.top,
            t: timestamp,
          ),
        );
      }
      if (points.isNotEmpty) {
        inkStrokes.add(mlkit.Stroke()..points = points);
      }
      timestamp += 60;
    }
    return mlkit.Ink()..strokes = inkStrokes;
  }

  static Rect strokeBounds(List<saber.Stroke> strokes) {
    final allPoints = strokes.expand((stroke) => stroke.points).toList();
    if (allPoints.isEmpty) return Rect.zero;
    const padding = 4.0;
    final minX =
        allPoints.map((p) => p.x).reduce((a, b) => a < b ? a : b) - padding;
    final minY =
        allPoints.map((p) => p.y).reduce((a, b) => a < b ? a : b) - padding;
    final maxX =
        allPoints.map((p) => p.x).reduce((a, b) => a > b ? a : b) + padding;
    final maxY =
        allPoints.map((p) => p.y).reduce((a, b) => a > b ? a : b) + padding;
    return Rect.fromLTRB(minX, minY, maxX, maxY);
  }

  /// Group strokes that are close to each other (one word = one group).
  static List<List<saber.Stroke>> groupStrokes(
      List<saber.Stroke> strokes, [double maxGap = 48.0]) {
    final groups = <List<saber.Stroke>>[];
    if (strokes.isEmpty) return groups;
    var current = <saber.Stroke>[strokes.first];
    var currentBox = strokeBounds([strokes.first]);
    for (int i = 1; i < strokes.length; i++) {
      final stroke = strokes[i];
      final box = strokeBounds([stroke]);
      if (_gapBetween(currentBox, box) <= maxGap) {
        current.add(stroke);
        currentBox = currentBox.expandToInclude(box);
      } else {
        groups.add(current);
        current = [stroke];
        currentBox = box;
      }
    }
    groups.add(current);
    return groups;
  }

  static double _gapBetween(Rect a, Rect b) {
    final dx = math.max(0.0, math.max(a.left - b.right, b.left - a.right));
    final dy = math.max(0.0, math.max(a.top - b.bottom, b.top - a.bottom));
    return math.sqrt(dx * dx + dy * dy);
  }
}
'''

engine_path = root / "lib/font_beautify/beautify_engine.dart"
engine_path.parent.mkdir(parents=True, exist_ok=True)
engine_path.write_text(ENGINE, encoding="utf-8")
print("created beautify_engine.dart")


# ---------- pubspec ----------
edit("pubspec.yaml", lambda s: once(
    s,
    "  perfect_freehand: ^2.5.1\n",
    "  perfect_freehand: ^2.5.1\n"
    "  google_mlkit_digital_ink_recognition: ^1.0.0\n",
))


# ---------- prefs ----------
edit("lib/data/prefs.dart", lambda s: once(
    s,
    "  final hideFingerDrawingToggle = PlainStow(",
    "  final beautifyLanguage = PlainStow<String>(\n"
    "    'beautifyLanguage',\n"
    "    'ar',\n"
    "    volatile: !_isOnMainIsolate,\n"
    "  );\n"
    "  final hideFingerDrawingToggle = PlainStow(",
))


# ---------- settings: language dropdown ----------
DROPDOWN = r'''                SettingsDropdown<String>(
                  title: 'لغة التعرّف / Recognition language',
                  subtitle: 'اللغة اللي بيتعرّف عليها الكتابة',
                  icon: Icons.translate,
                  pref: stows.beautifyLanguage,
                  options: const [
                    ToggleButtonsOption('ar', Text('العربية')),
                    ToggleButtonsOption('en-US', Text('English')),
                  ],
                ),
'''


def settings(s):
    key = "pref: stows.beautifyHandwriting,"
    if s.count(key) != 1:
        sys.exit("ANCHOR PROBLEM in settings: " + key)
    i = s.index(key)
    j = s.index("),\n", i) + 3
    return s[:j] + DROPDOWN + s[j:]


edit("lib/pages/home/settings.dart", settings)


# ---------- editor ----------
METHODS = r'''  void _queueBeautify(Stroke stroke) {
    _pendingBeautify.add(stroke);
    _beautifyTimer?.cancel();
    _beautifyTimer = Timer(const Duration(milliseconds: 1000), _runBeautify);
  }

  Future<void> _runBeautify() async {
    final pending = _pendingBeautify.toList();
    _pendingBeautify.clear();
    if (pending.isEmpty) return;
    try {
      final languageCode = stows.beautifyLanguage.value;
      final byPage = <int, List<Stroke>>{};
      for (final stroke in pending) {
        byPage.putIfAbsent(stroke.pageIndex, () => []).add(stroke);
      }
      for (final entry in byPage.entries) {
        for (final group in BeautifyEngine.groupStrokes(entry.value)) {
          final text = await BeautifyEngine.recognize(group, languageCode);
          if (!mounted) return;
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text(text.isEmpty ? 'لم يتم التعرف' : 'التعرف: $text'),
            ),
          );
        }
      }
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('خطأ في التعرف: $e')),
      );
    }
  }

'''

FIELDS = r'''  Timer? _beautifyTimer;
  final List<Stroke> _pendingBeautify = [];

'''


def editor(s):
    s = once(
        s,
        "import 'package:saber/data/extensions/matrix4_extensions.dart';",
        "import 'package:saber/font_beautify/beautify_engine.dart';\n"
        "import 'package:saber/data/extensions/matrix4_extensions.dart';",
    )
    s = once(
        s,
        "  ValueNotifier<QuillStruct?> quillFocus = ValueNotifier(null);",
        FIELDS + "  ValueNotifier<QuillStruct?> quillFocus = ValueNotifier(null);",
    )
    s = once(
        s,
        "  void selectionOffsetPage(Select select, int pageOffset) {",
        METHODS + "  void selectionOffsetPage(Select select, int pageOffset) {",
    )
    s = once(
        s,
        "history.recordChange(HistoricAdd(strokes: [newStroke], images: []));",
        "if (stows.beautifyHandwriting.value) {\n"
        "          _queueBeautify(newStroke);\n"
        "        }\n"
        "        history.recordChange(HistoricAdd(strokes: [newStroke], images: []));",
    )
    s = once(
        s,
        "  void dispose() {\n",
        "  void dispose() {\n"
        "    _beautifyTimer?.cancel();\n"
        "    _pendingBeautify.clear();\n",
    )
    return s


edit("lib/pages/editor/editor.dart", editor)
print("ALL DONE")
