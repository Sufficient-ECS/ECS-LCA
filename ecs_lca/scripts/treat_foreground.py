#!/usr/bin/env -S PYTHONPATH=${PWD} uv run

import os
import re
from datetime import datetime
from pathlib import Path

import click
import lca_algebraic as agb
import pandas as pd
from tqdm import tqdm

from ecs_lca import setup_project
from ecs_lca.acts.foreground import clean_reference_flow, get_reference_flow
from ecs_lca.ei_access import EI_Access
from ecs_lca.impacts.contribution import compute_impacts
from ecs_lca.impacts.monte_carlo import stoch_impacts
from ecs_lca.impacts.temporal import compute_temp_impacts
from ecs_lca.scripts.method_selector import MenuApp
from ecs_lca.utils.db import get_db_name, make_main_tech
from ecs_lca.utils.utils import load_tuple_file, resetParamsGroup, set_logging_level


@click.command()
@click.argument("input_files", nargs=-1, type=click.Path(exists=True))
@click.option(
    "-c",
    "--cdb_path",
    multiple=True,
    type=click.Path(exists=True),
    help="Custom database paths. Can be given multiple times.",
)
@click.option("-o", "--output_folder", default="./results", help="Output folder for results")
@click.option("-m", "--method_file", default="./results/method_list.txt", help="File of impact methods used")
@click.option("-p", "--premise_scenario_file", default=None, help="File of premise scenarios used for static LCA")
@click.option("-t", "--timex_scenario_file", default=None, help="File of premise scenarios used for Timex")
@click.option("-i", "--index", default=1, help="Project index")
@click.option("-e", "--existing", is_flag=True, help="If present, only treat elements without an existing result")
@click.option("-v", "--verbose", count=True, help="Increase verbosity (-v, -vv, -vvv)")
def run_lca(input_files, cdb_path, output_folder, method_file, premise_scenario_file, timex_scenario_file, index, existing, verbose):
    """
    Run LCA impacts on one or multiple YAML foreground files.
    """

    ei_acc = EI_Access()

    if not os.path.isfile(method_file):
        MenuApp(method_file).run()

    meth = load_tuple_file(method_file, sep=',')

    if len(meth) == 0:
        raise ValueError("Selected at least one impact method. Please run method_selector.py to regenerate file.")

    set_logging_level(verbose)
    if not input_files:
        raise click.UsageError("You must provide at least one input file.")

    # Ensure output directory exists
    os.makedirs(output_folder, exist_ok=True)

    output_folder = Path(output_folder)

    setup_project(cdb_path, f"ECS-LCA-{index}", [premise_scenario_file, timex_scenario_file])

    for filepath in tqdm(input_files, position=index):
        # Build output filenames
        base_name = Path(filepath).stem
        impacts_path = output_folder / f"{base_name}_impacts.csv"
        stoch_path = output_folder / f"{base_name}_stochastic.csv"

        lock_path = impacts_path.with_suffix(".lock")
        if existing:
            # Already completed
            if impacts_path.exists():
                continue

            # Atomically claim this input
            try:
                lock_path.touch(exist_ok=False)
            except FileExistsError:
                continue

        # Get reference flow
        reference_flow = get_reference_flow(filepath)

        # Deterministic impacts
        df_impacts = compute_impacts(reference_flow, meth)
        df_impacts.to_csv(impacts_path)

        # Stochastic impacts
        try:
            df_stoch = stoch_impacts(reference_flow, meth, n = 2**8)

            df_stoch.to_csv(stoch_path)
        except Exception as e:
            click.echo(f"Could not run stochastic, likely because no random variable, {e}")

        if timex_scenario_file != None:
            scenarios_tuple = load_tuple_file(timex_scenario_file, sep=',')
            seen = set()

            list_time_data, list_metrics_data = [], []

            for row in scenarios_tuple:
                pathway = (row[0], row[1])  # match on pathway

                if pathway in seen:
                    continue

                seen.add(pathway)

                col1, col2 = pathway

                name = f"ei_{ei_acc.system_model}_{ei_acc.version}_{col1}_{col2}"

                filtered = [
                    db for db in agb.database.list_databases().index
                    if db.startswith(name)
                ]
                filtered.sort()

                year_to_db = {
                    db : datetime.strptime(re.search(r"_(\d{4})", db).group(1), "%Y")
                    for db in filtered
                }

                make_main_tech(filtered[0])

                time_data, metrics_data = compute_temp_impacts(reference_flow, meth, year_to_db, meth)
                
                time_data["scenario"] = name
                list_time_data.append(time_data)

                metrics_data["scenario"] = name
                list_metrics_data.append(metrics_data)


            time_path = os.path.join(output_folder, f"{base_name}_temp_time.csv")
            time_data = pd.concat(list_time_data, ignore_index=True)
            time_data.to_csv(time_path)
            click.echo(f"Saved: {time_path}")

            metrics_path = os.path.join(output_folder, f"{base_name}_temp_metrics.csv")
            metrics_data = pd.concat(list_metrics_data, ignore_index=True)
            metrics_data.to_csv(metrics_path)
            click.echo(f"Saved: {metrics_path}")

            make_main_tech()

        if premise_scenario_file != None:
            scenarios_tuple = load_tuple_file(premise_scenario_file, sep=',')

            filtered = []
            for sc in scenarios_tuple:
                name = (
                    f"ei_{ei_acc.system_model}_{ei_acc.version}_{sc[0]}_{sc[1]}_{sc[2]}"
                )
                filtered.append(next((s for s in agb.database.list_databases().index if s.startswith(name)), None))


            for db in filtered:
                click.echo(f"Computing for database {db}")

                impacts_path = os.path.join(output_folder, f"{db}_{base_name}_impacts.csv")
                stoch_path = os.path.join(output_folder, f"{db}_{base_name}_stochastic.csv")

                make_main_tech(db)

                df_impacts = compute_impacts(reference_flow, meth)
                df_impacts.to_csv(impacts_path)

                try:
                    df_stoch = stoch_impacts(reference_flow, meth, n = 2**12)
                    df_stoch.to_csv(stoch_path)
                except Exception as e:
                    click.echo(f"Could not run stochastic, likely because no random variable, {e}")   

            make_main_tech()
        clean_reference_flow(reference_flow)
        resetParamsGroup(get_db_name(), f"fg_{base_name}")
        if existing:
            lock_path.unlink(missing_ok=True)

if __name__ == "__main__":
    run_lca()
