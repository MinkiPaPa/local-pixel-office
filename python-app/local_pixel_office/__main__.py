"""앱 진입점 / Application entry point."""

from __future__ import annotations

import runpy
import sys

from local_pixel_office.constants import MCP_ALLOWED_SERVER_MODULES
from local_pixel_office.runtime_paths import MCP_FROZEN_SERVER_FLAG


def _run_mcp_server_if_requested(argv: list[str]) -> bool:
    """
    frozen/.app 자식 MCP 모드 실행.
    When argv contains ``--mcp-server <module>``, run that MCP server and return True.
    """
    if MCP_FROZEN_SERVER_FLAG not in argv:
        return False
    try:
        flag_index = argv.index(MCP_FROZEN_SERVER_FLAG)
        module_name = argv[flag_index + 1]
    except (ValueError, IndexError):
        print(f"Error: {MCP_FROZEN_SERVER_FLAG} requires a module name.", file=sys.stderr)
        sys.exit(2)
    if module_name not in MCP_ALLOWED_SERVER_MODULES:
        print(f"Error: MCP module is not allowlisted: {module_name}", file=sys.stderr)
        sys.exit(2)
    # GUI 없이 서버 모듈 __main__ 실행 / Run server module as __main__ without GUI
    runpy.run_module(module_name, run_name="__main__")
    return True


def main() -> None:
    """메인 함수 / Main function."""
    if _run_mcp_server_if_requested(sys.argv[1:]):
        return
    from local_pixel_office.app_logging import install_crash_hook, setup_app_logging
    from local_pixel_office.gui.main_window import run_app

    setup_app_logging()
    install_crash_hook()
    run_app()


if __name__ == "__main__":
    main()
