import time
import itertools
import pandas as pd
import folium
import openrouteservice as ors

ORSkey = "eyJvcmciOiI1YjNjZTM1OTc4NTExMTAwMDFjZjYyNDgiLCJpZCI6Ijg4YzY3ZTY3ZDhlZjRjMGM4MzUwY2M3MjU0OWRmZjU0IiwiaCI6Im11cm11cjY0In0="
client = ors.Client(key=ORSkey)

locations = pd.read_csv("FoodstuffsLocations.csv")

store_coords = {
    row["Supermarket"]: [row["Long"], row["Lat"]]
    for _, row in locations.iterrows()
}
store_chain = {
    row["Supermarket"]: row["Type"]
    for _, row in locations.iterrows()
}

WAREHOUSE_NAME = "Warehouse"
warehouse_coord = store_coords[WAREHOUSE_NAME]

CHAIN_COLOURS = {
    "New World": "green",
    "New World Metro": "green",
    "Pak 'n Save": "red",
    "Four Square": "orange",
    "Warehouse": "black",
}

ROUTE_FILES = {
    "base_weekday": "weekdayroutes.csv",
    "base_saturday": "saturdayroutes.csv",
    "fuel_reduction_weekday": "fuelreductionweekday.csv",
    "fuel_reduction_saturday": "fuelreductionsat.csv",
}

MAP_TITLES = {
    "base_weekday": "Base Case - Weekday Routes",
    "base_saturday": "Base Case - Saturday Routes",
    "fuel_reduction_weekday": "Fuel Reduction - Weekday Routes",
    "fuel_reduction_saturday": "Fuel Reduction - Saturday Routes",
}

# A palette of visually distinct colours to cycle through per route
ROUTE_COLOUR_PALETTE = [
    "#e6194B", "#3cb44b", "#4363d8", "#f58231", "#911eb4",
    "#42d4f4", "#f032e6", "#bfef45", "#fabed4", "#469990",
    "#dcbeff", "#9A6324", "#800000", "#aaffc3", "#808000",
    "#ffd8b1", "#000075", "#a9a9a9", "#e6beff", "#ff4500",
    "#2f4f4f", "#008080", "#b03060", "#ff1493", "#00ced1",
    "#8b4513", "#556b2f", "#daa520", "#7b68ee", "#20b2aa",
    "#c71585", "#6495ed", "#ff8c00", "#8fbc8f", "#483d8b",
    "#8a2be2", "#ff6347", "#40e0d0", "#daa520", "#7fff00",
]


def build_base_map():
    """Creates a folium map with every store marker colour-coded by
    chain, plus the warehouse marked distinctly."""
    m = folium.Map(location=[-36.8485, 174.7633], zoom_start=11)

    for name, coord in store_coords.items():
        chain = store_chain[name]
        colour = CHAIN_COLOURS.get(chain, "gray")

        if name == WAREHOUSE_NAME:
            folium.Marker(
                location=list(reversed(coord)),
                tooltip="Warehouse",
                icon=folium.Icon(color="black", icon="warehouse", prefix="fa"),
            ).add_to(m)
        else:
            folium.CircleMarker(
                location=list(reversed(coord)),
                radius=5,
                color=colour,
                fill=True,
                fill_color=colour,
                fill_opacity=0.9,
                tooltip=f"{name} ({chain})",
            ).add_to(m)

    return m


def build_route_map(key: str):
    """Builds the full map for a given route file key, e.g.
    'base_weekday' or 'fuel_reduction_saturday'."""
    routes_df = pd.read_csv(ROUTE_FILES[key])
    routes_df = routes_df.dropna(subset=["Stores"])

    routes_df["store_list"] = routes_df["Stores"].apply(
        lambda s: [store.strip() for store in s.split("|")]
    )
    routes_df["shift_num"] = routes_df["Shift"].apply(
        lambda s: 1 if s.startswith("Shift 1") else 2
    )

    m = build_base_map()
    colour_cycle = itertools.cycle(ROUTE_COLOUR_PALETTE)
    failed_routes = []
    legend_entries = []

    for _, row in routes_df.iterrows():
        route_id = row["Route_ID"]
        shift = row["shift_num"]
        stop_names = row["store_list"]
        colour = next(colour_cycle)

        missing = [s for s in stop_names if s not in store_coords]
        if missing:
            print(f"{route_id}: could not find coordinates for {missing}, skipping")
            failed_routes.append(route_id)
            continue

        coords_sequence = [warehouse_coord] + [store_coords[s] for s in stop_names] + [warehouse_coord]

        try:
            directions = client.directions(
                coordinates=coords_sequence,
                profile="driving-hgv",
                format="geojson",
            )
        except Exception as e:
            print(f"{route_id} failed at ORS call: {e}")
            failed_routes.append(route_id)
            continue

        path_coords = directions["features"][0]["geometry"]["coordinates"]
        folium.PolyLine(
            locations=[list(reversed(c)) for c in path_coords],
            color=colour,
            weight=3,
            opacity=0.8,
            tooltip=f"{route_id} -- ${row['Cost']}",  # no shift label in tooltip
        ).add_to(m)

        legend_entries.append((route_id, colour))
        time.sleep(1.0)  # stay within ORS free-tier rate limits

    legend_rows = ""
    for route_id, colour in legend_entries:
        legend_rows += (
            f'<div><span style="display:inline-block;width:10px;height:10px;'
            f'background:{colour};margin-right:6px;"></span>'
            f'{route_id}</div>'
        )

    legend_html = f"""
   <div style="position: fixed; top: 10px; right: 10px; z-index: 9999;
               background: white; padding: 10px; border: 1px solid grey;
               border-radius: 5px; max-height: 90vh; overflow-y: auto;
               font-size: 11px;">
     <b>{MAP_TITLES[key]}</b><br>
     <div style="margin-top:4px; margin-bottom:6px;">
       <span style="color:green;">&#9679;</span> New World &nbsp;
       <span style="color:red;">&#9679;</span> Pak 'n Save &nbsp;
       <span style="color:orange;">&#9679;</span> Four Square &nbsp;
       <span style="color:black;">&#9679;</span> Warehouse
     </div>
     <hr style="margin:4px 0;">
     {legend_rows}
   </div>
   """
    m.get_root().html.add_child(folium.Element(legend_html))

    output_name = f"{key}_routes.html"
    m.save(output_name)
    print(f"Saved {output_name}")
    if failed_routes:
        print(f"  Routes that could not be drawn: {failed_routes}")

    return m


if __name__ == "__main__":
    build_route_map("base_weekday")
    time.sleep(20)  # let the ORS rate limit window reset between maps
    build_route_map("base_saturday")
    time.sleep(20)
    build_route_map("fuel_reduction_weekday")
    time.sleep(20)
    build_route_map("fuel_reduction_saturday")
