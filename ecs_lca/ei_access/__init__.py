import logging

import yaml

from ecs_lca.utils.utils import get_shared_dir


class EI_Access:
    def __init__(self, path="access.yaml"):
        access_file = get_shared_dir() / path

        if not access_file.exists():
            logging.warning("Please run manage_database to setup credentials.")
            return

        with access_file.open("r") as f:
            data = yaml.safe_load(f) or {}

        if not isinstance(data, dict):
            raise ValueError(f"{path} must contain a YAML mapping")

        for key, value in data.items():
            setattr(self, key, value)

    def check_use_imec_net_zero(self):
        if not self.use_imec_net_zero:
            return False
        
        if self.version != 3.11: # To update alongside imec_net_zero updates
            logging.warning("Wrong version for imec.net0.")
            return False

        return True