"""Populate the Relay staff inbox with three read-only delivery demo cases."""

from src.relay.demo_cases import seed_demo_cases
from src.relay.storage import get_engine


def main():
    for fixture_case, case_id in seed_demo_cases(get_engine()).items():
        print(f'{fixture_case}: {case_id}')


if __name__ == '__main__':
    main()
