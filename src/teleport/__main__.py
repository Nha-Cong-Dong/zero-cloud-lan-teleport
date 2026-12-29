from __future__ import annotations

import sys

if len(sys.argv) == 2 and sys.argv[1] in ("--version", "-V"):
    from teleport import __version__

    print(f"teleport {__version__}")
    raise SystemExit(0)

from teleport.cli import main

raise SystemExit(main())
