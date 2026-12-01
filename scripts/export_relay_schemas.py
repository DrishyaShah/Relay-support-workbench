"""Export the actual Pydantic contracts for fixture authors and future API implementations."""
import json
from src.relay.dataset import DATA
from src.relay.models import CONTRACT_MODELS

CONTRACTS = CONTRACT_MODELS

def export(directory=DATA):
    destination = directory / 'contracts'
    destination.mkdir(parents=True, exist_ok=True)
    for name, model in CONTRACTS.items():
        (destination / (name + '.schema.json')).write_text(json.dumps(model.model_json_schema(), indent=2) + '\n')

if __name__ == '__main__':
    export()
    print('Exported five Relay JSON Schema contracts.')
