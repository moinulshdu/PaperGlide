"""PaperGlide - a fast, clean PDF reader for Windows, macOS and Linux."""
__version__ = "1.4.1"
__date__ = "December 2026"
__author__ = "moinulshdu"
__email__ = "moinulshdu@gmail.com"

APP_NAME = "PaperGlide"
APP_ID = "moinulshdu.PaperGlide"
BUNDLE_ID = "io.github.moinulshdu.paperglide"

# Who made what. Shown in Help > About and in the README.
__concept__ = (
    "The idea, features and design of PaperGlide are by moinulshdu, who directed "
    "its development step by step and decided what the app should do."
)
__ai_assistance__ = (
    "The code and documentation were written with the help of Claude, an AI "
    "assistant made by Anthropic (model: Claude Opus 5.6, \"claude-opus-5-6\"), "
    "following moinulshdu's instructions, December 2026."
)
__license_note__ = (
    "PaperGlide is free for anyone to use, share and build upon. If it helps your "
    "work, a kind acknowledgment of the developer would be warmly appreciated. "
    "Questions, ideas and feedback are always welcome by email."
)


def acknowledgment():
    return "PDF reading and figure capture with PaperGlide %s by %s (%s)." % (
        __version__, __author__, __email__)
