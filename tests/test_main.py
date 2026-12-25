import socket
import unittest
from unittest import mock

from idotcontrol import __main__ as program


class StartTests(unittest.TestCase):
    def test_second_start_is_explained_before_touching_the_display(self):
        with socket.create_server(("127.0.0.1", 0)) as other:
            port = other.getsockname()[1]
            arguments = ["idotcontrol", "--no-browser", "--port", str(port)]
            with (
                mock.patch("sys.argv", arguments),
                mock.patch.object(program, "BleLink") as link,
                mock.patch.object(program.web, "run_app") as run,
                self.assertRaisesRegex(SystemExit, "already in use"),
            ):
                program.main()
        link.assert_not_called()
        run.assert_not_called()
        self.assertFalse(program.in_use(port))
