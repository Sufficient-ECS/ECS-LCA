import json
import logging
from collections.abc import Iterable
from functools import cache
from pathlib import Path

import bw2data as bd
import bw2io as bi
import lca_algebraic as agb
from premise import NewDatabase
from premise.utils import eidb_label
from premise_gwp import add_premise_gwp

from ecs_lca.acts.custom_activities import generate_activities
from ecs_lca.ei_access import EI_Access
from ecs_lca.ei_access.setup import setup_ecoinvent_database
from ecs_lca.utils.db import get_db_name, get_project_name
from ecs_lca.utils.utils import export_all_db_as_enum, load_tuple_file

agb.Settings.units_enabled = True
agb.unit_registry.auto_scale = True


def setup_project(custom_act_path, project_name, premise_file = []):
    """
    custom_act_path can be either a list of paths or a single path
    """

    if not isinstance(custom_act_path, Iterable) or isinstance(custom_act_path, (str, bytes)):
        custom_act_path = [custom_act_path]

    if not isinstance(premise_file, Iterable) or isinstance(premise_file, (str, bytes)):
        premise_file = [premise_file]

    p_name = get_project_name(project_name)
    setup_project_ei(p_name, premise_file)

    db = get_db_name()

    generate_activities(Path(__file__).resolve().parent/"smart_acts/yaml", db, "bg")

    for path in custom_act_path:
        generate_activities(path, db, "bg")

    export_all_db_as_enum(Path(__file__).resolve().parent/"../schemas/all_activities_enum.yaml")


def setup_project_ei(project_name, premise_file = []):
    bd.projects.set_current(project_name) # Set the current project, can be any name
    logging.debug("Setup ecoinvent")

    ei_acc = EI_Access()
    setup_ecoinvent_database(ei_acc)

    db = get_db_name()

    agb.resetDb(db)
    agb.resetParams()
    agb.setForeground(db)

    if ei_acc.check_use_imec_net_zero():
        init_imecnz_db(ei_acc)

    for path in premise_file:
        logging.debug(f"Setup premise with {path}")
        if path != None:
            init_premise(ei_acc, path)

def _newPremise_Database(scenarios, ei_acc):
    scenarios = json.loads(scenarios)
    add_premise_gwp()
    ndb = NewDatabase(
        scenarios=scenarios,
        source_db=agb.database._listTechBackgroundDbs()[0],
        source_version=ei_acc.version,
        key=ei_acc.premise_decryption_key,
        biosphere_name=agb.database._find_biosphere_db()
    )

    ndb.update()
    ndb.write_db_to_brightway()

def check_equal_premise_db(db1, already_existing):

    for db_name in already_existing:
        if db1.split(" ")[0] == db_name.split(" ")[0]:
            return db_name
    return False

def init_premise(ei_acc, premise_file):
    scenarios_tuple = load_tuple_file(premise_file, sep=',')

    scenarios = []

    already_existing = [db for db in agb.list_databases().index if db.startswith("ei_")]
        
    for scenario in scenarios_tuple:
        logging.debug(scenario)

        scenario_dic = {
            "model": scenario[0],
            "pathway": scenario[1],
            "year": scenario[2],
        }
        expected_label = eidb_label(
                    scenario_dic,
                    version=ei_acc.version,
                    system_model=ei_acc.system_model,
                )

        logging.debug(f"> {expected_label}")

        res = check_equal_premise_db(expected_label, already_existing)
        if res != False:
            already_existing.remove(res)
            continue

        scenarios.append(scenario_dic)

    if len(scenarios) == 0:
        return

    _newPremise_Database(json.dumps(scenarios, sort_keys=True), ei_acc)


def init_imecnz_db(ei_acc):

    if "exchange_mapping_database_v7.1" in bd.databases.keys():
        return

    imp = bi.ExcelImporter(ei_acc.imec_custom_db_path)
    imp.apply_strategies()
    imp.match_database('ecoinvent-3.11-cutoff', fields=('name', 'unit', 'location', 'reference product'))
    imp.statistics()

    logging.warning(list(imp.unlinked))
    imp.write_database()
