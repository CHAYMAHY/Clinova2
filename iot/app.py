# -*- coding: utf-8 -*-
"""
Clinova Medical Suite — Launcher
This file now serves as a launcher for the refactored application modules.
"""

from interface_gui import ClinovaApp

if __name__ == "__main__":
    app = ClinovaApp()
    app.mainloop()