from .config import Settings


def capabilities(config: Settings) -> dict:
    """Expose non-secret Terraform deployment metadata and truthful demo capabilities."""
    if config.agent_mode == 'aws' and config.harness_lab_config:
        return {**config.harness_lab_config, 'mode': 'aws', 'configured': True}
    return {
        'mode': config.agent_mode,
        'configured': False,
        'model': {'provider': 'demo' if config.agent_mode == 'mock' else 'aws', 'id': 'Simulated responses' if config.agent_mode == 'mock' else 'Configuration not synchronized'},
        'capabilities': [
            {'id': 'orders', 'title': 'Business tools', 'enabled': True, 'execution': 'FastAPI', 'description': 'A real account-scoped order lookup. Model events are simulated in demo mode.', 'prompt': 'Check order TS-1001'},
            {'id': 'time', 'title': 'Current date & time', 'enabled': config.agent_mode == 'mock', 'execution': 'FastAPI', 'description': 'Use the clock tool to resolve the current date.', 'prompt': 'What time is it in Tokyo?'},
        ],
        'provider_limitations': ['Apply Terraform and run scripts/configure_aws.py to synchronize the deployed learning capabilities.'],
    }
