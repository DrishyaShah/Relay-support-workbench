"""Permanently purge conversations inactive for 30 days and expired visitor sessions."""
import json
from src.relay.conversations import ConversationStore
from src.relay.rate_limits import prune_rate_limits
from src.relay.storage import get_engine

if __name__ == '__main__':
    engine = get_engine()
    print(json.dumps({**ConversationStore(engine).cleanup(), 'expired_rate_limits': prune_rate_limits(engine)}))
