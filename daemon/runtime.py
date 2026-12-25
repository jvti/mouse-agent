"""What is made once at the start and used everywhere. Read it as runtime.NAME, never import the names:
they are filled in after the other modules have loaded.
"""

import registry

PLUGINS = registry.Registry()  # every tool; loaded in main()
LIFE = None  # life.Life, set in Agent.start
UPGRADE = None  # self_upgrade.Upgrade, the same
