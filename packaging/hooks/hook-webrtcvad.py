# This project uses the maintained wheels, whose distribution name differs from the import.
from PyInstaller.utils.hooks import copy_metadata

datas = copy_metadata("webrtcvad-wheels")
