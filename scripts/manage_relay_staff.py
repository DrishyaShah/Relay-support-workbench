"""Provision or deactivate a support account from the Relay backend."""

import argparse
from getpass import getpass

from src.relay.staff import deactivate_staff, provision_staff
from src.relay.storage import get_engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['create', 'deactivate'])
    parser.add_argument('email')
    args = parser.parse_args()
    try:
        if args.action == 'create':
            password = getpass('Staff password: ')
            if password != getpass('Confirm password: '):
                parser.error('Passwords do not match.')
            email = provision_staff(get_engine(), args.email, password)
            print(f'Created staff account for {email}.')
        else:
            deactivate_staff(get_engine(), args.email)
            print('Deactivated the staff account and revoked its sessions.')
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
