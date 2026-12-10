import pathlib
import sys

root = pathlib.Path(sys.argv[1])


def once(path, old, new):
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        sys.exit(f"ANCHOR PROBLEM ({count}): {path.relative_to(root)} :: {old[:140]!r}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def create(rel, content):
    path = root / rel
    if path.exists():
        sys.exit(f"REFUSING TO OVERWRITE existing file: {rel}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print("created", rel)


# This stage intentionally requires stage3.py to have run first.
editor = root / "lib/pages/editor/editor.dart"
if "import 'package:saber/font_beautify/beautify_engine.dart';" not in editor.read_text(encoding="utf-8"):
    sys.exit("STAGE 3 NOT FOUND: beautify_engine import is missing")


MODEL = r'''import 'dart:math' as math;
import 'dart:ui' show Rect;

import 'package:fixnum/fixnum.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:material_ui/material_ui.dart';

class BeautifiedText {
  final String text;
  final String fontFamily;
  final Rect rect;
  final double fontSize;
  final Color color;
  final bool rtl;
  final bool customFont;

  const BeautifiedText({
    required this.text,
    required this.fontFamily,
    required this.rect,
    required this.fontSize,
    required this.color,
    required this.rtl,
    this.customFont = false,
  });

  Map<String, dynamic> toJson() => {
    't': text,
    'f': fontFamily,
    'x': rect.left,
    'y': rect.top,
    'w': rect.width,
    'h': rect.height,
    's': fontSize,
    'c': color.toARGB32(),
    'r': rtl,
    'u': customFont,
  };

  factory BeautifiedText.fromJson(Map<String, dynamic> json) {
    final int colorValue = switch (json['c']) {
      final int value => value,
      final Int64 value => value.toInt(),
      _ => throw FormatException('Invalid beautified-text color: ${json['c']}'),
    };
    return BeautifiedText(
      text: json['t'] as String,
      fontFamily: json['f'] as String,
      rect: Rect.fromLTWH(
        (json['x'] as num).toDouble(),
        (json['y'] as num).toDouble(),
        (json['w'] as num).toDouble(),
        (json['h'] as num).toDouble(),
      ),
      fontSize: (json['s'] as num).toDouble(),
      color: Color(colorValue),
      rtl: json['r'] as bool? ?? false,
      customFont: json['u'] as bool? ?? false,
    );
  }

  static TextStyle styleFor({
    required String family,
    required double size,
    required Color color,
    required bool customFont,
  }) {
    final fallback = TextStyle(fontSize: size, color: color);
    if (customFont) return fallback.copyWith(fontFamily: family);
    return GoogleFonts.getFont(family, textStyle: fallback);
  }

  static double fitFontSize({
    required String text,
    required Rect rect,
  }) {
    if (text.isEmpty || rect.width <= 0 || rect.height <= 0) return 1;
    final glyphCount = text.runes.length.clamp(1, 1000);
    final heightLimit = rect.height * 0.82;
    final widthLimit = rect.width / (glyphCount * 0.68);
    return math.max(1.0, math.min(heightLimit, widthLimit));
  }
}
'''


REGISTRY = r'''import 'dart:io';
import 'dart:typed_data';
import 'dart:ui' show FontLoader;

import 'package:flutter/foundation.dart';
import 'package:path/path.dart' as p;

class BeautifyFontRegistry {
  BeautifyFontRegistry._();

  static const arabicFonts = <String>[
    'Cairo',
    'Tajawal',
    'Amiri',
    'Noto Naskh Arabic',
    'Almarai',
  ];
  static const englishFonts = <String>[
    'Roboto',
    'Inter',
    'Lato',
    'Montserrat',
    'Open Sans',
  ];

  static final ValueNotifier<List<String>> customFamilies =
      ValueNotifier<List<String>>([]);
  static late String _dataDirectory;

  static List<String> get availableFamilies => [
    ...{...arabicFonts, ...englishFonts},
    ...customFamilies.value,
  ];

  static String get directoryPath => p.join(_dataDirectory, 'beautify_fonts');

  static bool isCustom(String family) => customFamilies.value.contains(family);

  static Future<void> load(String dataDirectory) async {
    _dataDirectory = dataDirectory;
    final directory = Directory(directoryPath);
    await directory.create(recursive: true);
    final loaded = <String>[];
    await for (final entity in directory.list(followLinks: false)) {
      if (entity is! File) continue;
      final extension = p.extension(entity.path).toLowerCase();
      if (extension != '.ttf' && extension != '.otf') continue;
      final family = p.basenameWithoutExtension(entity.path);
      try {
        await _register(family, await entity.readAsBytes());
        loaded.add(family);
      } catch (_) {
        // Ignore invalid font files; the rest of the app remains usable.
      }
    }
    customFamilies.value = loaded.toSet().toList()..sort();
  }

  static Future<String> importFont(String fileName, Uint8List bytes) async {
    if (bytes.isEmpty) throw Exception('ملف الخط فاضي');
    final extension = p.extension(fileName).toLowerCase();
    if (extension != '.ttf' && extension != '.otf') {
      throw Exception('اختار ملف TTF أو OTF');
    }
    final rawName = p.basenameWithoutExtension(fileName);
    var family = rawName.replaceAll(RegExp(r'[^A-Za-z0-9_-]'), '_');
    if (family.isEmpty) family = 'ImportedFont';
    final existing = availableFamilies.toSet();
    final baseFamily = family;
    int suffix = 2;
    while (existing.contains(family)) {
      family = '${baseFamily}_$suffix';
      suffix++;
    }

    final directory = Directory(directoryPath);
    await directory.create(recursive: true);
    final target = File(p.join(directory.path, '$family$extension'));
    await target.writeAsBytes(bytes, flush: true);
    await _register(family, bytes);
    customFamilies.value = [...customFamilies.value, family]..sort();
    return family;
  }

  static Future<void> _register(String family, Uint8List bytes) async {
    final loader = FontLoader(family);
    loader.addFont(Future.value(ByteData.sublistView(bytes)));
    await loader.load();
  }
}
'''


LAYER = r'''import 'package:material_ui/material_ui.dart';
import 'package:saber/font_beautify/beautified_text.dart';

class BeautifiedTextLayer extends StatelessWidget {
  const new({super.key, required this.items});

  final List<BeautifiedText> items;

  @override
  Widget build(BuildContext context) {
    return IgnorePointer(
      child: Stack(
        fit: StackFit.expand,
        children: [
          for (final item in items)
            Positioned.fromRect(
              rect: item.rect,
              child: FittedBox(
                fit: BoxFit.contain,
                alignment: item.rtl ? Alignment.centerRight : Alignment.centerLeft,
                child: Directionality(
                  textDirection: item.rtl ? TextDirection.rtl : TextDirection.ltr,
                  child: Text(
                    item.text,
                    maxLines: 1,
                    softWrap: false,
                    textAlign: item.rtl ? TextAlign.right : TextAlign.left,
                    style: BeautifiedText.styleFor(
                      family: item.fontFamily,
                      size: item.fontSize,
                      color: item.color,
                      customFont: item.customFont,
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
'''


FONT_SETTINGS = r'''import 'package:file_picker/file_picker.dart';
import 'package:material_ui/material_ui.dart';
import 'package:saber/components/settings/settings_button.dart';
import 'package:saber/components/settings/settings_dropdown.dart';
import 'package:saber/data/prefs.dart';
import 'package:saber/font_beautify/beautify_font_registry.dart';

class BeautifyFontSettings extends StatefulWidget {
  const new({super.key});

  @override
  State<BeautifyFontSettings> createState() => _BeautifyFontSettingsState();
}

class _BeautifyFontSettingsState extends State<BeautifyFontSettings> {
  @override
  void initState() {
    BeautifyFontRegistry.customFamilies.addListener(_onFontsChanged);
    super.initState();
  }

  void _onFontsChanged() {
    if (mounted) setState(() {});
  }

  Future<void> _importFont() async {
    try {
      final result = await FilePicker.pickFiles(
        type: FileType.custom,
        allowedExtensions: const ['ttf', 'otf'],
        withData: true,
      );
      if (result == null || result.files.isEmpty) return;
      final file = result.files.single;
      final bytes = file.bytes ?? await file.readAsBytes();
      final family = await BeautifyFontRegistry.importFont(file.name, bytes);
      stows.beautifyFontFamily.value = family;
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('تم استيراد الخط: $family')),
      );
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('تعذر استيراد الخط: $error')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final families = BeautifyFontRegistry.availableFamilies;
    return Column(
      children: [
        SettingsDropdown<String>(
          title: 'خط النص الناتج / Output font',
          subtitle: 'اختار خط عربي أو إنجليزي',
          icon: Icons.font_download,
          pref: stows.beautifyFontFamily,
          options: [
            for (final family in families)
              ToggleButtonsOption(family, Text(family)),
          ],
        ),
        SettingsButton(
          title: 'استيراد خط / Import font',
          subtitle: 'ملف TTF أو OTF',
          icon: Icons.add,
          onPressed: _importFont,
        ),
      ],
    );
  }

  @override
  void dispose() {
    BeautifyFontRegistry.customFamilies.removeListener(_onFontsChanged);
    super.dispose();
  }
}
'''


create("lib/font_beautify/beautified_text.dart", MODEL)
create("lib/font_beautify/beautify_font_registry.dart", REGISTRY)
create("lib/components/canvas/beautified_text_layer.dart", LAYER)
create("lib/components/settings/beautify_font_settings.dart", FONT_SETTINGS)


# ---------- dependency and preferences ----------
pubspec = root / "pubspec.yaml"
once(
    pubspec,
    "  google_mlkit_digital_ink_recognition: ^1.0.0\n",
    "  google_mlkit_digital_ink_recognition: ^1.0.0\n  google_fonts: ^9.0.0\n",
)

prefs = root / "lib/data/prefs.dart"
once(
    prefs,
    "  final hideFingerDrawingToggle = PlainStow(\n",
    "  final beautifyFontFamily = PlainStow<String>(\n"
    "    'beautifyFontFamily',\n"
    "    'Cairo',\n"
    "    volatile: !_isOnMainIsolate,\n"
    "  );\n"
    "  final hideFingerDrawingToggle = PlainStow(\n",
)


# ---------- file format version ----------
core_info = root / "lib/data/editor/editor_core_info.dart"
once(
    core_info,
    "  /// Version history:\n  /// - 19: Assets are now stored in separate files, and added the `sba` file format.\n",
    "  /// Version history:\n"
    "  /// - 20: Store beautified handwriting as positioned, editable text.\n"
    "  /// - 19: Assets are now stored in separate files, and added the `sba` file format.\n",
)
once(
    core_info,
    "  static const sbnVersion = 19;\n",
    "  static const sbnVersion = 20;\n",
)


# ---------- page persistence/model ----------
page = root / "lib/data/editor/page.dart"
once(
    page,
    "import 'package:flutter_quill/flutter_quill.dart';\n",
    "import 'package:flutter_quill/flutter_quill.dart';\n"
    "import 'package:saber/font_beautify/beautified_text.dart';\n",
)
once(
    page,
    "  final List<Stroke> strokes;\n",
    "  final List<Stroke> strokes;\n"
    "  final List<BeautifiedText> beautifiedTexts;\n",
)
once(
    page,
    "      strokes.isEmpty &&\n",
    "      strokes.isEmpty &&\n"
    "      beautifiedTexts.isEmpty &&\n",
)
once(
    page,
    "    for (final image in images) {\n      maxY = max(maxY, image.dstRect.bottom);\n    }\n",
    "    for (final image in images) {\n      maxY = max(maxY, image.dstRect.bottom);\n    }\n"
    "    for (final text in beautifiedTexts) {\n"
    "      maxY = max(maxY, text.rect.bottom);\n"
    "    }\n",
)
once(
    page,
    "  new({\n    Size? size,\n    double? width,\n    double? height,\n    List<Stroke>? strokes,\n    List<EditorImage>? images,\n",
    "  new({\n    Size? size,\n    double? width,\n    double? height,\n    List<Stroke>? strokes,\n    List<BeautifiedText>? beautifiedTexts,\n    List<EditorImage>? images,\n",
)
once(
    page,
    "       strokes = strokes ?? [],\n       laserStrokes = [],\n",
    "       strokes = strokes ?? [],\n"
    "       beautifiedTexts = beautifiedTexts ?? [],\n"
    "       laserStrokes = [],\n",
)
once(
    page,
    "      images: parseImagesJson(\n",
    "      beautifiedTexts: (json['bt'] as List?)\n"
    "              ?.cast<Map<String, dynamic>>()\n"
    "              .map(BeautifiedText.fromJson)\n"
    "              .toList() ??\n"
    "          [],\n"
    "      images: parseImagesJson(\n",
)
once(
    page,
    "    if (images.isNotEmpty)\n      'i': images.map((image) => image.toJson(assets)).toList(),\n",
    "    if (images.isNotEmpty)\n      'i': images.map((image) => image.toJson(assets)).toList(),\n"
    "    if (beautifiedTexts.isNotEmpty)\n"
    "      'bt': beautifiedTexts.map((text) => text.toJson()).toList(),\n",
)
once(
    page,
    "    for (final image in images) image.pageIndex = pageIndex;\n",
    "    for (final image in images) image.pageIndex = pageIndex;\n",
)
once(
    page,
    "    List<Stroke>? strokes,\n    List<EditorImage>? images,\n    QuillStruct? quill,\n",
    "    List<Stroke>? strokes,\n"
    "    List<BeautifiedText>? beautifiedTexts,\n"
    "    List<EditorImage>? images,\n"
    "    QuillStruct? quill,\n",
)
once(
    page,
    "    strokes: strokes ?? this.strokes,\n    images: images ?? this.images,\n",
    "    strokes: strokes ?? this.strokes,\n"
    "    beautifiedTexts: beautifiedTexts ?? this.beautifiedTexts,\n"
    "    images: images ?? this.images,\n",
)


# ---------- canvas layer ----------
canvas = root / "lib/components/canvas/inner_canvas.dart"
once(
    canvas,
    "import 'package:saber/components/canvas/_canvas_background_painter.dart';\n",
    "import 'package:saber/components/canvas/_canvas_background_painter.dart';\n"
    "import 'package:saber/components/canvas/beautified_text_layer.dart';\n",
)
once(
    canvas,
    "                Positioned(\n                  top: 0,\n",
    "                BeautifiedTextLayer(items: page.beautifiedTexts),\n"
    "                Positioned(\n                  top: 0,\n",
)


# ---------- undo history ----------
history = root / "lib/data/editor/editor_history.dart"
once(
    history,
    "import 'package:saber/components/canvas/image/editor_image.dart';\n",
    "import 'package:saber/components/canvas/image/editor_image.dart';\n"
    "import 'package:saber/font_beautify/beautified_text.dart';\n",
)
once(
    history,
    "class const HistoricAdd({\n  required final List<Stroke> strokes,\n  required final List<EditorImage> images,\n}) extends Historic {\n"
    "  @override\n  HistoricDelete reverse() => .new(strokes: strokes, images: images);\n}\n",
    "class const HistoricAdd({\n"
    "  required final List<Stroke> strokes,\n"
    "  required final List<EditorImage> images,\n"
    "  this.textsByPage = const {},\n"
    "}) extends Historic {\n"
    "  final Map<int, List<BeautifiedText>> textsByPage;\n"
    "  @override\n"
    "  HistoricDelete reverse() => .new(\n"
    "    strokes: strokes, images: images, textsByPage: textsByPage,\n"
    "  );\n}\n",
)
once(
    history,
    "class const HistoricDelete({\n  required final List<Stroke> strokes,\n  required final List<EditorImage> images,\n}) extends Historic {\n"
    "  @override\n  HistoricAdd reverse() => .new(strokes: strokes, images: images);\n}\n",
    "class const HistoricDelete({\n"
    "  required final List<Stroke> strokes,\n"
    "  required final List<EditorImage> images,\n"
    "  this.textsByPage = const {},\n"
    "}) extends Historic {\n"
    "  final Map<int, List<BeautifiedText>> textsByPage;\n"
    "  @override\n"
    "  HistoricAdd reverse() => .new(\n"
    "    strokes: strokes, images: images, textsByPage: textsByPage,\n"
    "  );\n}\n",
)

HISTORY_REPLACE = r'''
/// Replaces a group of handwriting strokes with real text.
class const HistoricBeautify({
  required final int pageIndex,
  required final List<Stroke> strokes,
  required final List<BeautifiedText> texts,
  this.reversed = false,
}) extends Historic {
  final bool reversed;

  @override
  HistoricBeautify reverse() => .new(
    pageIndex: pageIndex,
    strokes: strokes,
    texts: texts,
    reversed: !reversed,
  );
}
'''
history.write_text(history.read_text(encoding="utf-8") + HISTORY_REPLACE, encoding="utf-8")
print("edited lib/data/editor/editor_history.dart")


# ---------- settings controls ----------
settings = root / "lib/pages/home/settings.dart"
once(
    settings,
    "import 'package:saber/components/settings/settings_button.dart';\n",
    "import 'package:saber/components/settings/beautify_font_settings.dart';\n"
    "import 'package:saber/components/settings/settings_button.dart';\n",
)
once(
    settings,
    "                SettingsDropdown<String>(\n"
    "                  title: 'لغة التعرّف / Recognition language',\n"
    "                  subtitle: 'اللغة اللي بيتعرّف عليها الكتابة',\n"
    "                  icon: Icons.translate,\n"
    "                  pref: stows.beautifyLanguage,\n"
    "                  options: const [\n"
    "                    ToggleButtonsOption('ar', Text('العربية')),\n"
    "                    ToggleButtonsOption('en-US', Text('English')),\n"
    "                  ],\n"
    "                ),\n",
    "                SettingsDropdown<String>(\n"
    "                  title: 'لغة التعرّف / Recognition language',\n"
    "                  subtitle: 'اللغة اللي بيتعرّف عليها الكتابة',\n"
    "                  icon: Icons.translate,\n"
    "                  pref: stows.beautifyLanguage,\n"
    "                  options: const [\n"
    "                    ToggleButtonsOption('ar', Text('العربية')),\n"
    "                    ToggleButtonsOption('en-US', Text('English')),\n"
    "                  ],\n"
    "                ),\n"
    "                const BeautifyFontSettings(),\n",
)


# ---------- runtime font registration ----------
main = root / "lib/main.dart"
once(
    main,
    "import 'package:saber/data/file_manager/file_manager.dart';\n",
    "import 'package:saber/data/file_manager/file_manager.dart';\n"
    "import 'package:saber/font_beautify/beautify_font_registry.dart';\n",
)
once(
    main,
    "  setLocale();\n",
    "  await BeautifyFontRegistry.load(FileManager.documentsDirectory);\n"
    "  setLocale();\n",
)


# ---------- real replacement and eraser/history integration ----------
editor = root / "lib/pages/editor/editor.dart"
once(
    editor,
    "import 'package:flutter/services.dart';\n",
    "import 'package:flutter/services.dart';\n"
    "import 'package:google_fonts/google_fonts.dart';\n",
)
once(
    editor,
    "import 'package:saber/font_beautify/beautify_engine.dart';\n",
    "import 'package:saber/font_beautify/beautified_text.dart';\n"
    "import 'package:saber/font_beautify/beautify_engine.dart';\n"
    "import 'package:saber/font_beautify/beautify_font_registry.dart';\n",
)
once(
    editor,
    "  final List<Stroke> _pendingBeautify = [];\n",
    "  final List<Stroke> _pendingBeautify = [];\n"
    "  final List<BeautifiedText> _erasedBeautifiedTexts = [];\n",
)
once(
    editor,
    "        for (final image in historic.images) {\n"
    "          coreInfo.pages[image.pageIndex].images.remove(image);\n"
    "        }\n"
    "        removeExcessPages();\n",
    "        for (final image in historic.images) {\n"
    "          coreInfo.pages[image.pageIndex].images.remove(image);\n"
    "        }\n"
    "        for (final entry in historic.textsByPage.entries) {\n"
    "          if (entry.key < coreInfo.pages.length) {\n"
    "            coreInfo.pages[entry.key].beautifiedTexts.removeWhere(\n"
    "              entry.value.contains,\n"
    "            );\n"
    "          }\n"
    "        }\n"
    "        removeExcessPages();\n",
)
once(
    editor,
    "        for (final image in historic.images) {\n"
    "          createPage(image.pageIndex);\n"
    "          coreInfo.pages[image.pageIndex].images.add(image);\n"
    "          image.newImage = true;\n"
    "        }\n",
    "        for (final image in historic.images) {\n"
    "          createPage(image.pageIndex);\n"
    "          coreInfo.pages[image.pageIndex].images.add(image);\n"
    "          image.newImage = true;\n"
    "        }\n"
    "        for (final entry in historic.textsByPage.entries) {\n"
    "          createPage(entry.key);\n"
    "          coreInfo.pages[entry.key].beautifiedTexts.addAll(entry.value);\n"
    "        }\n",
)
once(
    editor,
    "      case (final HistoricPageDelete historic):\n",
    "      case (final HistoricBeautify historic):\n"
    "        final page = coreInfo.pages[historic.pageIndex];\n"
    "        if (historic.reversed) {\n"
    "          page.strokes.removeWhere(historic.strokes.contains);\n"
    "          page.beautifiedTexts.addAll(historic.texts);\n"
    "        } else {\n"
    "          page.beautifiedTexts.removeWhere(historic.texts.contains);\n"
    "          for (final stroke in historic.strokes) {\n"
    "            page.insertStroke(stroke);\n"
    "          }\n"
    "        }\n"
    "\n"
    "      case (final HistoricPageDelete historic):\n",
)

# Erase text under the eraser head at draw start and during a drag.
once(
    editor,
    "    history.canRedo = false;\n\n    if (currentTool is Pen) {\n",
    "    history.canRedo = false;\n"
    "    _erasedBeautifiedTexts.clear();\n\n"
    "    if (currentTool is Pen) {\n",
)
once(
    editor,
    "    } else if (currentTool is Eraser) {\n"
    "      for (final stroke in (currentTool as Eraser).checkForOverlappingStrokes(\n"
    "        position,\n"
    "        page.strokes,\n"
    "      )) {\n"
    "        page.strokes.remove(stroke);\n"
    "      }\n"
    "      removeExcessPages();\n"
    "    } else if (currentTool is Select) {\n",
    "    } else if (currentTool is Eraser) {\n"
    "      for (final stroke in (currentTool as Eraser).checkForOverlappingStrokes(\n"
    "        position,\n"
    "        page.strokes,\n"
    "      )) {\n"
    "        page.strokes.remove(stroke);\n"
    "      }\n"
    "      _eraseBeautifiedTextsAt(position, page);\n"
    "      removeExcessPages();\n"
    "    } else if (currentTool is Select) {\n",
)
once(
    editor,
    "      page.redrawStrokes();\n"
    "      removeExcessPages();\n"
    "    } else if (currentTool is Select) {\n",
    "      final erasedText = _eraseBeautifiedTextsAt(position, page);\n"
    "      page.redrawStrokes();\n"
    "      if (erasedText) setState(() {});\n"
    "      removeExcessPages();\n"
    "    } else if (currentTool is Select) {\n",
)

# Add helper and replace SnackBar-only recognition with persisted text.
old_method = r'''  Future<void> _runBeautify() async {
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
new_method = r'''  bool _eraseBeautifiedTextsAt(Offset position, EditorPage page) {
    if (currentTool is! Eraser) return false;
    final radius = (currentTool as Eraser).size / 2;
    final erased = page.beautifiedTexts
        .where((text) => text.rect.inflate(radius).contains(position))
        .toList();
    if (erased.isEmpty) return false;
    page.beautifiedTexts.removeWhere(erased.contains);
    _erasedBeautifiedTexts.addAll(erased);
    return true;
  }

  Future<void> _runBeautify() async {
    final pending = _pendingBeautify.toList();
    _pendingBeautify.clear();
    if (pending.isEmpty || !stows.beautifyHandwriting.value) return;
    try {
      final languageCode = stows.beautifyLanguage.value;
      final fontFamily = stows.beautifyFontFamily.value;
      final customFont = BeautifyFontRegistry.isCustom(fontFamily);
      final rtl = languageCode == 'ar';
      final byPage = <int, List<Stroke>>{};
      for (final stroke in pending) {
        byPage.putIfAbsent(stroke.pageIndex, () => []).add(stroke);
      }
      for (final entry in byPage.entries) {
        if (entry.key >= coreInfo.pages.length) continue;
        final page = coreInfo.pages[entry.key];
        for (final group in BeautifyEngine.groupStrokes(entry.value)) {
          if (group.any((stroke) => !page.strokes.contains(stroke))) continue;
          final text = await BeautifyEngine.recognize(group, languageCode);
          if (text.trim().isEmpty || !mounted) continue;

          final rect = BeautifyEngine.strokeBounds(group);
          if (!customFont) {
            GoogleFonts.getFont(fontFamily);
            await GoogleFonts.pendingFonts();
          }
          final fontSize = BeautifiedText.fitFontSize(
            text: text,
            rect: rect,
          );
          final beautified = BeautifiedText(
            text: text,
            fontFamily: fontFamily,
            rect: rect,
            fontSize: fontSize,
            color: group.first.color,
            rtl: rtl,
            customFont: customFont,
          );

          if (group.any((stroke) => !page.strokes.contains(stroke))) continue;
          setState(() {
            page.strokes.removeWhere(group.contains);
            page.beautifiedTexts.add(beautified);
            history.recordChange(
              HistoricBeautify(
                pageIndex: entry.key,
                strokes: group,
                texts: [beautified],
              ),
            );
          });
          page.redrawStrokes();
          autosaveAfterDelay();
        }
      }
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('تعذر تحويل الكتابة: $error')),
      );
    }
  }
'''
once(editor, old_method, new_method)

# Record removed beautified text in eraser history.
once(
    editor,
    "        final erased = (currentTool as Eraser).onDragEnd();\n"
    "        if (stylusButtonWasPressed || stows.disableEraserAfterUse.value) {\n",
    "        final erased = (currentTool as Eraser).onDragEnd();\n"
    "        final erasedTexts = _erasedBeautifiedTexts.toList();\n"
    "        _erasedBeautifiedTexts.clear();\n"
    "        if (stylusButtonWasPressed || stows.disableEraserAfterUse.value) {\n",
)
once(
    editor,
    "        if (erased.isEmpty) return;\n"
    "        history.recordChange(HistoricDelete(strokes: erased, images: []));\n",
    "        if (erased.isEmpty && erasedTexts.isEmpty) return;\n"
    "        history.recordChange(\n"
    "          HistoricDelete(\n"
    "            strokes: erased,\n"
    "            images: [],\n"
    "            textsByPage: erasedTexts.isEmpty ? const {} : {dragPageIndex!: erasedTexts},\n"
    "          ),\n"
    "        );\n",
)

# Page clearing must also remove/restore text through ordinary undo.
once(
    editor,
    "      final removedImages = page.images.toList();\n"
    "      page.strokes.clear();\n"
    "      page.images.clear();\n",
    "      final removedImages = page.images.toList();\n"
    "      final removedBeautifiedTexts = page.beautifiedTexts.toList();\n"
    "      page.strokes.clear();\n"
    "      page.images.clear();\n"
    "      page.beautifiedTexts.clear();\n",
)
once(
    editor,
    "      page.beautifiedTexts.clear();\n"
    "      removeExcessPages();\n"
    "      history.recordChange(\n"
    "        HistoricDelete(strokes: removedStrokes, images: removedImages),\n",
    "      page.beautifiedTexts.clear();\n"
    "      removeExcessPages();\n"
    "      history.recordChange(\n"
    "        HistoricDelete(\n"
    "          strokes: removedStrokes,\n"
    "          images: removedImages,\n"
    "          textsByPage: removedBeautifiedTexts.isEmpty\n"
    "              ? const {}\n"
    "              : {pageIndex: removedBeautifiedTexts},\n"
    "        ),\n",
)
once(
    editor,
    "      final removedImages = <EditorImage>[];\n"
    "      for (final page in coreInfo.pages) {\n"
    "        removedStrokes.addAll(page.strokes);\n"
    "        removedImages.addAll(page.images);\n"
    "        page.strokes.clear();\n"
    "        page.images.clear();\n"
    "      }\n",
    "      final removedImages = <EditorImage>[];\n"
    "      final removedTextsByPage = <int, List<BeautifiedText>>{};\n"
    "      for (int i = 0; i < coreInfo.pages.length; i++) {\n"
    "        final page = coreInfo.pages[i];\n"
    "        removedStrokes.addAll(page.strokes);\n"
    "        removedImages.addAll(page.images);\n"
    "        if (page.beautifiedTexts.isNotEmpty) {\n"
    "          removedTextsByPage[i] = page.beautifiedTexts.toList();\n"
    "        }\n"
    "        page.strokes.clear();\n"
    "        page.images.clear();\n"
    "        page.beautifiedTexts.clear();\n"
    "      }\n",
)
once(
    editor,
    "        HistoricDelete(strokes: removedStrokes, images: removedImages),\n",
    "        HistoricDelete(\n"
    "          strokes: removedStrokes,\n"
    "          images: removedImages,\n"
    "          textsByPage: removedTextsByPage,\n"
    "        ),\n",
)

# Keep imported text when duplicating a page.
once(
    editor,
    "          images: page.images\n"
    "              .map((image) => image.copy()..pageIndex += 1)\n"
    "              .toList(),\n"
    "          quill: QuillStruct(\n",
    "          images: page.images\n"
    "              .map((image) => image.copy()..pageIndex += 1)\n"
    "              .toList(),\n"
    "          beautifiedTexts: page.beautifiedTexts.toList(),\n"
    "          quill: QuillStruct(\n",
)

# Clean pending erase state on editor disposal.
once(
    editor,
    "    _beautifyTimer?.cancel();\n    _pendingBeautify.clear();\n",
    "    _beautifyTimer?.cancel();\n"
    "    _pendingBeautify.clear();\n"
    "    _erasedBeautifiedTexts.clear();\n",
)


# ---------- completion ----------
print("ALL STAGE 4 CHANGES APPLIED")
