import sys
import os

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

def install_reports():
    import threading
    from modules.diagnostics import report
    previous,worker = sys.excepthook,threading.excepthook
    def handle(kind, error, trace):
        report(error)
        previous(kind,error,trace)
    def thread_handler(args):
        report(args.exc_value)
        worker(args)
    sys.excepthook=handle
    threading.excepthook=thread_handler


if __name__ == "__main__":
    install_reports()

from gui.app import main

if __name__ == "__main__":
    main()
