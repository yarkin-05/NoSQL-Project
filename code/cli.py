import argparse
import os
from getpass import getpass
from pathlib import Path

from DocuMind.code.services.documents import upload_document
from DocuMind.code.services.users import (
    authenticate,
    create_session,
    get_session_user,
    register_user,
    revoke_session,
)


SESSION_FILE = Path(__file__).with_name('.nosql_session')


def _read_session_token():
    try:
        token = SESSION_FILE.read_text(encoding='utf-8').strip()
    except FileNotFoundError:
        return None
    return token or None


def _save_session_token(token):
    SESSION_FILE.write_text(token + '\n', encoding='utf-8')
    os.chmod(SESSION_FILE, 0o600)


def _clear_session_token():
    try:
        SESSION_FILE.unlink()
    except FileNotFoundError:
        pass


def _discard_session(token):
    try:
        revoke_session(token)
    finally:
        _clear_session_token()


def main():
    parser = argparse.ArgumentParser(description='DocuMind command line')
    commands = parser.add_subparsers(dest='command', required=True)

    register = commands.add_parser('register', help='Create a user account')
    register.add_argument('--user-id', required=True)
    register.add_argument('--name', required=True)
    register.add_argument('--email', required=True)

    login = commands.add_parser('login', help='Log in and create a session')
    login.add_argument('--user-id', required=True)

    commands.add_parser('logout', help='End the current login session')

    upload = commands.add_parser(
        'upload', help='Upload a document using the current login session'
    )
    upload.add_argument('--file', required=True)
    upload.add_argument('--title', required=True)
    upload.add_argument('--tag', action='append', default=[])
    upload.add_argument('--category', default='Uncategorized')
    upload.add_argument('--summary', default='')
    upload.add_argument('--document-id')

    args = parser.parse_args()

    if args.command == 'register':
        user = register_user(
            args.user_id, args.name, args.email, getpass('Password: ')
        )
        print(f"Registered user: {user['user_id']}")
        return 0

    if args.command == 'login':
        user = authenticate(args.user_id, getpass('Password: '))
        if user is None:
            print('Invalid user ID or password.')
            return 1

        old_token = _read_session_token()
        if old_token:
            revoke_session(old_token)
        token = create_session(user['user_id'])
        try:
            _save_session_token(token)
        except OSError:
            _discard_session(token)
            raise
        try:
            from DocuMind.code.services.activity_log import log_activity

            log_activity(user['user_id'], 'LOGIN')
        except Exception as error:
            try:
                _discard_session(token)
            except Exception as cleanup_error:
                raise RuntimeError(
                    'Cassandra LOGIN logging failed and session cleanup also '
                    'failed; inspect the local session and MongoDB sessions.'
                ) from cleanup_error
            raise RuntimeError(
                'Cassandra LOGIN logging failed; the new session was revoked.'
            ) from error
        print(f"Logged in as: {user['name']}")
        return 0

    if args.command == 'logout':
        token = _read_session_token()
        if token is None:
            print('No active login session.')
            return 0

        revoked = revoke_session(token)
        _clear_session_token()
        if revoked:
            print('Logged out.')
        else:
            print('Session was already expired or logged out.')
        return 0

    token = _read_session_token()
    if token is None:
        print('Not logged in. Run `python cli.py login --user-id <user-id>` first.')
        return 1

    user = get_session_user(token)
    if user is None:
        _clear_session_token()
        print('Session expired or invalid. Log in again.')
        return 1

    document = upload_document(
        token,
        args.file,
        args.title,
        args.tag,
        document_id=args.document_id,
        category=args.category,
        summary=args.summary,
    )
    print(
        f"Uploaded document: {document['document_id']} "
        f"for {user['user_id']}"
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
