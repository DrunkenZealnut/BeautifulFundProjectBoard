"""Connect an existing business account to Auth. Passwords are never CLI arguments."""
import argparse
import getpass
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from api._account import AccountService, AccountError, uuid_string
from api._supabase import SupabaseServer, ServiceError


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('user_id',nargs='?')
    parser.add_argument('--dry-run',action='store_true')
    parser.add_argument('--recover',metavar='OPERATION_UUID')
    args=parser.parse_args()
    try:
        if not args.user_id and not args.recover:
            parser.error('Provide user_id or --recover.')
        uuid_string(args.recover or args.user_id)
        key=os.environ.get('SUPABASE_SERVICE_ROLE_KEY') or getpass.getpass('Service role key: ')
        server=SupabaseServer(os.environ.get('VITE_SUPABASE_URL',''),key)
        accounts=AccountService(server)
        if args.recover:
            if args.dry_run:
                print('Recovery requires a separate explicit invocation without --dry-run.')
                return 0
            result=accounts.recover(args.recover)
            print('Recovery:',result['id'],result['state'])
        elif args.dry_run:
            row=accounts._user(args.user_id)
            print('Business ID:',row['id'],'Auth:', 'linked' if row.get('auth_user_id') else 'needs linking')
        else:
            password=getpass.getpass('Actual account password (8+ characters, no default password): ')
            if password != getpass.getpass('Confirm password: '):
                raise AccountError('INVALID_INPUT')
            result=accounts.link_existing(args.user_id,password)
            print('Linked business ID:',result['id'])
        return 0
    except (AccountError,ServiceError) as exc:
        print('Operation failed:',getattr(exc,'code','SERVICE_UNAVAILABLE'))
        return 1


if __name__=='__main__':
    raise SystemExit(main())
