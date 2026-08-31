import pandas as pd
from pulp import *
from constraints import df, stores, weekday_demand, saturday_demand, evaluate_route, locations
from routes import nearest_neighbour_route, savings_algorithm, geographic_clustering_routes, random_sample_routes, kmeans_cluster_routes


pd.set_option('display.max_columns', None)
pd.set_option('display.width', None)


#WEEKDAY
weekday_routes = []
for start_store in stores:
  route = nearest_neighbour_route(start_store, stores, weekday_demand, df)
  weekday_routes.append(route)


weekday_savings = savings_algorithm(stores, weekday_demand, df)
weekday_routes = weekday_routes + weekday_savings


weekday_geo = geographic_clustering_routes(stores, weekday_demand, df, locations)
weekday_routes = weekday_routes + weekday_geo


weekday_random = random_sample_routes(stores, weekday_demand, df, num_samples=2000, group_size_range=(2, 4))
weekday_routes = weekday_routes + weekday_random


weekday_kmeans = kmeans_cluster_routes(stores, weekday_demand, df, locations, k=15)
weekday_routes = weekday_routes + weekday_kmeans


weekday_unique = []
seen = []
for route in weekday_routes:
  if route not in seen:
      seen.append(route)
      weekday_unique.append(route)


print(f"WEEKDAY: {len(weekday_unique)} unique routes")


weekday_results = []
for route in weekday_unique:
   result = evaluate_route(route, weekday_demand, df)
   weekday_results.append({
       "stores": " | ".join(result["stores"]),
       "num_stores": len(result["stores"]),
       "pallets": result["pallets"],
       "time_hr": result["time_hr"],
       "cost": result["cost"]
   })
weekday_df = pd.DataFrame(weekday_results)


print()


#SATURDAY
saturday_stores = []
for s in stores:
  if saturday_demand[s] > 0:
      saturday_stores.append(s)


saturday_routes = []


for start_store in saturday_stores:
  route = nearest_neighbour_route(start_store, saturday_stores, saturday_demand, df)
  saturday_routes.append(route)


saturday_savings = savings_algorithm(saturday_stores, saturday_demand, df)
saturday_routes = saturday_routes + saturday_savings


saturday_geo = geographic_clustering_routes(saturday_stores, saturday_demand, df, locations)
saturday_routes = saturday_routes + saturday_geo


saturday_random = random_sample_routes(saturday_stores, saturday_demand, df, num_samples=2000, group_size_range=(2, 12))
saturday_routes = saturday_routes + saturday_random


saturday_kmeans = kmeans_cluster_routes(saturday_stores, saturday_demand, df, locations, k=15)
saturday_routes = saturday_routes + saturday_kmeans


saturday_unique = []
seen = []
for route in saturday_routes:
  if route not in seen:
      seen.append(route)
      saturday_unique.append(route)


print(f"SATURDAY: {len(saturday_unique)} unique routes")


saturday_results = []
for route in saturday_unique:
   result = evaluate_route(route, saturday_demand, df)
   saturday_results.append({
       "stores": " | ".join(result["stores"]),
       "num_stores": len(result["stores"]),
       "pallets": result["pallets"],
       "time_hr": result["time_hr"],
       "cost": result["cost"]
   })
saturday_df = pd.DataFrame(saturday_results)


with pd.ExcelWriter("CandidateRoutes.xlsx", engine="openpyxl") as writer:
   weekday_df.to_excel(writer, sheet_name="Weekday", index=False)
   saturday_df.to_excel(writer, sheet_name="Saturday", index=False)


print("Exported to CandidateRoutes.xlsx")


routes_df = pd.read_excel("CandidateRoutes.xlsx", sheet_name="Weekday")


route_ids = ["R" + str(i) for i in range(len(routes_df))]


route_cost = {}
route_stores = {}
for i, route_id in enumerate(route_ids):
   route_cost[route_id] = routes_df.loc[i, "cost"]
   route_stores[route_id] = routes_df.loc[i, "stores"].split(" | ")