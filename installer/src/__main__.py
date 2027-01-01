import sys
if sys.version_info < (3, 8):
    sys.exit("This installer needs Python 3.8 or newer. You have %d.%d." % sys.version_info[:2])
import installer
sys.exit(installer.run())
