"""Send a job report by email through CARC's mail relay (runs on the node's own python3).

The nodes' `mail` command cannot deliver (postfix there has no postfix user), but the relay
postfix is configured with accepts mail directly (tested Oct 8, job 12849340). Python 3.6 on
the nodes, so nothing newer than that is used.

    <body on stdin> | python3 notify.py <to> <subject>
"""

import smtplib
import socket
import subprocess
import sys
from email.message import EmailMessage


def relay() -> str:
    out = subprocess.run(
        ["/usr/sbin/postconf", "-h", "relayhost"],
        stdout=subprocess.PIPE,
        universal_newlines=True,  # noqa: UP021  (text= needs 3.7; the nodes run 3.6)
    ).stdout
    return out.strip().strip("[]") or "localhost"


def main() -> None:
    to, subject = sys.argv[1], sys.argv[2]
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = to
    message["To"] = to
    message.set_content(sys.stdin.read() or "(no details)")
    with smtplib.SMTP(relay(), 25, timeout=30) as server:
        server.send_message(message)
    print("report mailed to", to, "from", socket.gethostname())


if __name__ == "__main__":
    main()
