import pandas as pd
import random
from constraints import df, stores, weekday_demand, saturday_demand, evaluate_route, locations
from sklearn.cluster import KMeans


pd.set_option('display.max_columns', None)
pd.set_option('display.width', None)


#1. builds one route starting from a given store, adding the nearest unvisited store each step,
#stopping once the next nearest store would break the pallet cap
def nearest_neighbour_route(start, all_stores, demand, df):
   route = [start]
   remaining = []
   for s in all_stores:
       if s != start:
           remaining.append(s)


   current = start
   while remaining:
       nearest = remaining[0]
       shortest_time = df.loc[current, nearest]
       for s in remaining:
           travel_time = df.loc[current, s]
           if travel_time < shortest_time:
               nearest = s
               shortest_time = travel_time


       trial_route = route + [nearest]
       result = evaluate_route(trial_route, demand, df)


       if result["feasible"]:
           route = trial_route
           current = nearest
           remaining.remove(nearest)
       else:
           remaining.remove(nearest)


   return route


#2. calculates the time-savings for every possible pair of stores, how much time you'd
#save by combining them into one trip instead of two separate o
def calculate_savings(stores, df):
   savings_list = []
   already_checked = []


   for a in stores:
       for b in stores:
           if a == b:
               continue


           pair = [a, b]
           pair_reversed = [b, a]
           if pair in already_checked or pair_reversed in already_checked:
               continue
           already_checked.append(pair)


           solo_a = df.loc["Warehouse", a] + df.loc[a, "Warehouse"]
           solo_b = df.loc["Warehouse", b] + df.loc[b, "Warehouse"]
           combined = df.loc["Warehouse", a] + df.loc[a, b] + df.loc[b, "Warehouse"]
           savings = solo_a + solo_b - combined


           savings_list.append((savings, a, b))


   savings_list.sort(reverse=True)
   return savings_list


#2. starts with every store as its own solo route, then repeatedly merges the pair of routes that
#saves the most driving time, as long as the merge stays feasible
def savings_algorithm(stores, demand, df):
   routes = []
   for s in stores:
       routes.append([s])


   savings_list = calculate_savings(stores, df)


   for savings, a, b in savings_list:
       route_a = None
       route_b = None
       for r in routes:
           if a in r:
               route_a = r
           if b in r:
               route_b = r


       if route_a is route_b:
           continue


       if route_a[-1] != a or route_b[0] != b:
           continue


       trial_route = route_a + route_b
       result = evaluate_route(trial_route, demand, df)


       if result["feasible"]:
           routes.remove(route_a)
           routes.remove(route_b)
           routes.append(trial_route)


   return routes


#3. splits stores into 4 rough geographic zones (NE/NW/SE/SW) based on their position
#relative to the average lat/long of all stores
def assign_zones(stores, locations):
   lats = []
   longs = []
   for s in stores:
       lats.append(locations.loc[s, "Lat"])
       longs.append(locations.loc[s, "Long"])


   mid_lat = sum(lats) / len(lats)
   mid_long = sum(longs) / len(longs)


   zones = {}
   for s in stores:
       store_lat = locations.loc[s, "Lat"]
       store_long = locations.loc[s, "Long"]


       if store_lat >= mid_lat and store_long >= mid_long:
           zone = "NE"
       elif store_lat >= mid_lat and store_long < mid_long:
           zone = "NW"
       elif store_lat < mid_lat and store_long >= mid_long:
           zone = "SE"
       else:
           zone = "SW"


       zones[s] = zone


   return zones


#3. runs nearest-neighbour separately within each geographic zone
def geographic_clustering_routes(stores, demand, df, locations):
   zones = assign_zones(stores, locations)


   all_routes = []
   for zone_name in ["NE", "NW", "SE", "SW"]:
       zone_stores = []
       for s in stores:
           if zones[s] == zone_name:
               zone_stores.append(s)


       for start_store in zone_stores:
           route = nearest_neighbour_route(start_store, zone_stores, demand, df)
           all_routes.append(route)


   return all_routes


#4.randomly picks a group of 2-5 stores, there is no logic about which stores to pick
#there's no "best choice" being made anywhere
def random_sample_routes(stores, demand, df, num_samples, group_size_range):
   sampled_routes = []
   for i in range(num_samples):
       group_size = random.randint(group_size_range[0], group_size_range[1])
       random_group = random.sample(stores, group_size)


       result = evaluate_route(random_group, demand, df)
       if result["feasible"]:
           sampled_routes.append(random_group)


   return sampled_routes


#uses k-means clustering (based on lat/long) to group stores geographically,
#splitting any cluster that's over the pallet cap into smaller sub-clusters,
#then solves the ordering within each cluster using nearest-neighbour (a TSP heuristic)
def kmeans_cluster_routes(stores, demand, df, locations, k=15):
   coords = locations.loc[stores, ["Lat", "Long"]].values
   kmeans = KMeans(n_clusters=k, random_state=42, n_init=10)
   labels = kmeans.fit_predict(coords)


   #group stores by their assigned cluster
   clusters = {}
   for store, label in zip(stores, labels):
       clusters.setdefault(label, []).append(store)


   #recursively split any cluster whose total demand is over 16 pallets
   final_clusters = []
   def split_if_needed(cluster_stores):
       total = sum(demand[s] for s in cluster_stores)
       if total <= 16 or len(cluster_stores) <= 1:
           final_clusters.append(cluster_stores)
           return
       coords2 = locations.loc[cluster_stores, ["Lat", "Long"]].values
       km2 = KMeans(n_clusters=2, random_state=42, n_init=10)
       labels2 = km2.fit_predict(coords2)
       sub_clusters = {}
       for s, l in zip(cluster_stores, labels2):
           sub_clusters.setdefault(l, []).append(s)
       for group in sub_clusters.values():
           split_if_needed(group)


   for cluster_stores in clusters.values():
       split_if_needed(cluster_stores)


   #within each final cluster, solve the visiting order (TSP) using nearest-neighbour
   routes = []
   for cluster_stores in final_clusters:
       if not cluster_stores:
           continue
       route = nearest_neighbour_route(cluster_stores[0], cluster_stores, demand, df)
       routes.append(route)


   return routes
