
import lca_algebraic as agb
import pandas as pd
from bw_timex import TimexLCA

from ecs_lca.ei_access import EI_Access
from ecs_lca.utils.db import get_db_name


def compute_temp_impacts(ref_flow, impacts, year_to_db, methods):
    ei_acc = EI_Access()

    db = get_db_name()
    agb.freezeParams(db)

    time_dfs = []
    metrics_dfs = []

    exchs = {}

    year_to_db[db] = "dynamic"
    if ei_acc.check_use_imec_net_zero():
        year_to_db["exchange_mapping_database"] = 'dynamic'
    for meth in methods:
        for act in ref_flow[0]:
            lca = TimexLCA(
                demand={act : 1},
                method=meth,
                database_dates = year_to_db,
            )

            timeline = lca.build_timeline(temporal_grouping="month")

            lca.lci()
            lca.static_lcia()
            lca.dynamic_lcia(metric="radiative_forcing")
            r_forcing = lca.dynamic_score

            r_forcing_temp_data = (
                lca.characterized_inventory.copy()
                .groupby(["date", "activity"])
                .sum()
                .reset_index()
                .drop(columns=["flow"], errors="ignore")
                .rename(columns={"amount": "radiative_forcing"})
            )


            lca.dynamic_lcia(metric="GWP")

            df = pd.DataFrame({
                "static_score" :      [lca.static_score],
                "base_lca" :          [lca.base_lca.score],
                "radiative_forcing" : [r_forcing],
                "dynamic_GWP" :       [lca.dynamic_score],
                "activity" :          [act["name"]]
            })
            metrics_dfs.append(df)

            dyn_gwp_temp_data = (
                lca.characterized_inventory.copy()
                .groupby(["date", "activity"])
                .sum()
                .reset_index()
                .drop(columns=["flow"], errors="ignore")
                .rename(columns={"amount": "dynamic_GWP"})
            )



            merged = r_forcing_temp_data.merge(
                dyn_gwp_temp_data,
                on=["date", "activity"],
                how="outer",
            )

            merged["method"] = "-".join(meth[1:])
            merged["activity"] = act["name"]

            time_dfs.append(merged)

    time_df = pd.concat(time_dfs, ignore_index=True)
    metrics_df = pd.concat(metrics_dfs, ignore_index=True)
    return time_df, metrics_df