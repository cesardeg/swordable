#!/usr/bin/env python3

import os
import sys
import subprocess

def main():
    """
    Wrapper script for desktop builds (Windows, macOS, Linux).

    This script acts as a shortcut, calling the main build script
    (common/build.py) with the 'desktop' platform pre-selected. All arguments
    passed to this script (e.g., dat_path, --locale, --help) are forwarded.
    """
    # Get the directory of this script (e.g., /path/to/swordable/tools/desktop)
    script_dir = os.path.dirname(os.path.realpath(__file__))

    # Find the main build.py script at the tools folder (one level up)
    tools_root = os.path.dirname(script_dir)
    main_build_script = os.path.join(tools_root, 'common', 'build.py')

    # Construct the command to call the main script
    # e.g., "python3 /path/to/build.py desktop [args...]"
    # Using a list copy to satisfy the linter's slice indexing check
    args_list = list(sys.argv)
    command = [sys.executable, main_build_script, 'desktop'] + args_list[1:]

    # Execute the command and exit with its status code
    result = subprocess.run(command)
    sys.exit(result.returncode)

if __name__ == "__main__":
    main()