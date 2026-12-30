# PyInstaller recipe for PaperGlide (Windows, macOS, Linux). Run from the project folder:
#   python -m PyInstaller --noconfirm packaging/paperglide.spec
import os
import re
import sys

from PyInstaller.utils.hooks import collect_all, copy_metadata

ROOT = os.path.dirname(SPECPATH)
VERSION = re.search(r'__version__ = "([^"]+)"', open(os.path.join(ROOT, "paperglide", "__init__.py"), encoding="utf-8").read()).group(1)
ASSETS = os.path.join(ROOT, "paperglide", "assets")

if not os.path.exists(os.path.join(ASSETS, "voice", "kokoro.onnx")):
    raise SystemExit("The voice is missing. Run first: python packaging/get_voice.py")
datas = [(ASSETS, "paperglide/assets"), (os.path.join(ROOT, "LICENSE"), "."), (os.path.join(ROOT, "THIRD_PARTY_NOTICES.md"), ".")]
binaries, hidden = [], ["PySide6.QtTextToSpeech", "PySide6.QtMultimedia", "soundfile", "PySide6.QtSvg", "PySide6.QtPrintSupport", "PySide6.QtNetwork"]
for name in ("ziamath", "ziafont", "latex2mathml", "rapidocr_onnxruntime", "pypdfium2", "pypdfium2_raw", "pikepdf"):
    d, b, h = collect_all(name)
    datas += d
    binaries += b
    hidden += h
for name in ("PySide6", "pypdfium2", "pikepdf", "numpy", "Pillow", "rapidocr-onnxruntime", "onnxruntime", "soundfile", "ziamath", "ziafont", "latex2mathml"):
    datas += copy_metadata(name)

a = Analysis([os.path.join(ROOT, "PaperGlide.pyw")], pathex=[ROOT], binaries=binaries, datas=datas, hiddenimports=hidden,
             runtime_hooks=[os.path.join(SPECPATH, "rthook_cv2.py")],
             excludes=["tkinter", "matplotlib", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml", "PySide6.QtQuick",
                       "PySide6.QtPdf", "PySide6.Qt3DCore", "PySide6.QtCharts", "IPython", "pytest"])

# parts of Qt that PaperGlide never uses
DROP = re.compile(r"(Qt6?(WebEngine|Quick|Qml|Pdf|3D|Charts|DataVis|Designer|VirtualKeyboard|Labs|ShaderTools))|translations[\\/]qtwebengine", re.I)
a.binaries = [x for x in a.binaries if not DROP.search(x[0])]
a.datas = [x for x in a.datas if not DROP.search(x[0])]

pyz = PYZ(a.pure)
icon = os.path.join(ASSETS, "icon.icns" if sys.platform == "darwin" else "icon.ico")
version_file = None
if sys.platform.startswith("win"):
    n = tuple(int(x) for x in (VERSION + ".0.0.0").split(".")[:4])
    version_file = os.path.join(ROOT, "build", "version.txt")
    os.makedirs(os.path.dirname(version_file), exist_ok=True)
    with open(version_file, "w", encoding="utf-8") as fh:
        fh.write("""VSVersionInfo(ffi=FixedFileInfo(filevers=%r, prodvers=%r), kids=[StringFileInfo([StringTable('040904B0', [
StringStruct('CompanyName', 'moinulshdu'), StringStruct('FileDescription', 'PaperGlide'), StringStruct('FileVersion', '%s'),
StringStruct('ProductName', 'PaperGlide'), StringStruct('ProductVersion', '%s'), StringStruct('OriginalFilename', 'PaperGlide.exe')])]),
VarFileInfo([VarStruct('Translation', [1033, 1200])])])""" % (n, n, VERSION, VERSION))

exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PaperGlide", console=False, icon=icon, version=version_file, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="PaperGlide", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(coll, name="PaperGlide.app", icon=icon, bundle_identifier="io.github.moinulshdu.paperglide", version=VERSION, info_plist={
        "CFBundleName": "PaperGlide", "CFBundleDisplayName": "PaperGlide", "CFBundleShortVersionString": VERSION, "CFBundleVersion": VERSION,
        "NSHighResolutionCapable": True, "NSPrincipalClass": "NSApplication", "NSRequiresAquaSystemAppearance": False, "LSMinimumSystemVersion": "15.0",
        "LSApplicationCategoryType": "public.app-category.productivity",
        "CFBundleDocumentTypes": [{"CFBundleTypeName": "PDF document", "CFBundleTypeRole": "Editor", "LSHandlerRank": "Alternate",
                                   "LSItemContentTypes": ["com.adobe.pdf"]},
                                  {"CFBundleTypeName": "PaperGlide word library", "CFBundleTypeRole": "Editor", "LSHandlerRank": "Owner",
                                   "LSItemContentTypes": ["io.github.moinulshdu.paperglide.words"]}],
        "UTExportedTypeDeclarations": [{"UTTypeIdentifier": "io.github.moinulshdu.paperglide.words", "UTTypeDescription": "PaperGlide word library",
                                        "UTTypeConformsTo": ["public.utf8-plain-text"], "UTTypeTagSpecification": {"public.filename-extension": ["pgwords"]}}]})
