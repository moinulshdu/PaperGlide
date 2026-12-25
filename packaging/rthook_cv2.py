# Runs first in the built app. OpenCV loads itself in two steps and searches sys.path for the second one;
# in a Mac .app it would find its first half again and stop with "recursion is detected".
# This switch of OpenCV makes it look in its own folder first.
import sys

sys.OpenCV_REPLACE_SYS_PATH_0 = True
