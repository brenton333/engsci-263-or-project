import pandas as pd
import numpy as np
import math
from loaddata import df


#load the data and convert column headers from text strings into real dates
demand_raw = pd.read_csv("FoodstuffsDemand2026.csv", index_col=0)
demand_raw.columns = pd.to_datetime(demand_raw.columns, dayfirst=True)


#remove the outliers and kings bday
demand_raw = demand_raw.replace(120, np.nan)
demand_raw = demand_raw.replace(40, np.nan)
demand_raw = demand_raw.drop(columns=pd.Timestamp("2026-06-01"))


#split the dates into weekday (mon-fri) and saturday lists
weekday_dates = [d for d in demand_raw.columns if d.dayofweek in [0, 1, 2, 3, 4]]
saturday_dates = [d for d in demand_raw.columns if d.dayofweek == 5]


weekday_pools = {}
saturday_pools = {}


#collects all weekday demand and saturday demand for each store
for store in demand_raw.index:
   weekday_values = demand_raw.loc[store, weekday_dates].dropna().tolist()
   saturday_values = demand_raw.loc[store, saturday_dates].dropna().tolist()


   weekday_pools[store] = weekday_values
   saturday_pools[store] = saturday_values


#the fixed numbers for constraints
pallet_cap = 16
unload_sec_per_pallet = 18 * 60
rate_normal = 220
rate_overtime = 310
overtime_threshold_hr = 3.5
wet_lease_per_block = 1400


skip_penalty_pak_n_save = 1500
skip_penalty_other = 800


#traffic parameters per (day_type, shift)
traffic_params = {
   ("weekday", "morning"):    {"mean": 1.47, "sd": 0.12},   # weekday 8am-2pm
   ("weekday", "afternoon"):  {"mean": 1.60, "sd": 0.21},   # weekday 2pm-8pm
   ("saturday", "morning"):   {"mean": 1.36, "sd": 0.13},   # saturday 8am-2pm
   ("saturday", "afternoon"): {"mean": 1.42, "sd": 0.04},   # saturday 2pm-8pm
}


#draws a random traffic multiplier (lognormal, right-skewed, always > 0)
def draw_traffic_multiplier(day_type, shift):
   params = traffic_params[(day_type, shift)]
   mean, sd = params["mean"], params["sd"]
   sigma = np.sqrt(np.log(1 + (sd / mean) ** 2))
   mu = np.log(mean) - sigma ** 2 / 2


   return np.random.lognormal(mean=mu, sigma=sigma)


#calculates a route's baseline time using average historical demand
def calculate_baseline_time_hr(store_sequence, demand_pools, df):
   full_route = ["Warehouse"] + store_sequence + ["Warehouse"]


   total_pallets = 0
   for store in store_sequence:
       pool = demand_pools[store]
       total_pallets += sum(pool) / len(pool)


   drive_sec = 0
   for i in range(len(full_route) - 1):
       origin = full_route[i]
       dest = full_route[i + 1]
       drive_sec += df.loc[origin, dest]


   unload_sec = total_pallets * unload_sec_per_pallet
   return (drive_sec + unload_sec) / 3600


#assigns each route to morning and afternoon, a route goes morning only if it's less than 6hrs so it can come back before
#afternoon shift and restricts afternoon to be less than 20
def assign_shifts(routes, demand_pools, df, morning_time_limit_hr=6.0, shift_capacity=20):
   forced_afternoon = []
   eligible_for_either = []


   for route in routes:
       baseline_hr = calculate_baseline_time_hr(route, demand_pools, df)
       if baseline_hr < morning_time_limit_hr:
           eligible_for_either.append(route)
       else:
           forced_afternoon.append(route)


   if len(forced_afternoon) > shift_capacity:
       raise ValueError(f"Afternoon needs {len(forced_afternoon)} routes, over the {shift_capacity} limit.")


   afternoon_room_left = shift_capacity - len(forced_afternoon)
   morning_room_left = shift_capacity


   if len(eligible_for_either) > afternoon_room_left + morning_room_left:
       total_afternoon_needed = len(forced_afternoon) + max(0, len(eligible_for_either) - morning_room_left)
       raise ValueError(f"Afternoon needs {total_afternoon_needed} routes, over the {shift_capacity} limit.")


   # forced-afternoon routes are already placed
   morning_routes = []
   afternoon_routes = list(forced_afternoon)


   # shuffle the remaining eligible routes into random order, then
   # randomly assign each one to whichever shift still has room
   shuffled = eligible_for_either.copy()
   np.random.shuffle(shuffled)


   for route in shuffled:
       can_go_morning = len(morning_routes) < morning_room_left
       can_go_afternoon = len(afternoon_routes) < shift_capacity


       if can_go_morning and can_go_afternoon:
           # both have room, pick one at random
           if np.random.rand() < 0.5:
               morning_routes.append(route)
           else:
               afternoon_routes.append(route)
       elif can_go_morning:
           morning_routes.append(route)
       else:
           afternoon_routes.append(route)


   tagged_routes = [(r, "morning") for r in morning_routes] + [(r, "afternoon") for r in afternoon_routes]
   return tagged_routes


def simulate_route_cost(store_sequence, today_demand, today_traffic, df, shift):
   full_route = ["Warehouse"] + store_sequence + ["Warehouse"]


   total_pallets = 0
   store_draws = {}
   for store in store_sequence:
       store_draws[store] = today_demand[store]
       total_pallets += today_demand[store]


   traffic_multiplier = today_traffic[shift]


   drive_sec = 0
   for i in range(len(full_route) - 1):
       origin = full_route[i]
       dest = full_route[i + 1]
       drive_sec += df.loc[origin, dest]
   drive_sec *= traffic_multiplier


   wet_lease_cost = 0
   remaining_capacity = pallet_cap
   stores_needing_wetlease = {}


   for store in store_sequence:
       demand = store_draws[store]
       if demand <= remaining_capacity:
           remaining_capacity -= demand
       else:
           stores_needing_wetlease[store] = demand


   if stores_needing_wetlease:
       wet_lease_drive_sec = 0
       wet_lease_unload_sec = 0
       for store, pallets in stores_needing_wetlease.items():
           wet_lease_drive_sec += (df.loc["Warehouse", store] + df.loc[store, "Warehouse"]) * traffic_multiplier
           wet_lease_unload_sec += pallets * unload_sec_per_pallet


       wet_lease_time_hr = (wet_lease_drive_sec + wet_lease_unload_sec) / 3600
       blocks_needed = math.ceil(wet_lease_time_hr / 2)
       wet_lease_cost = wet_lease_per_block * blocks_needed


   pallets_on_truck = pallet_cap - remaining_capacity
   unload_sec = pallets_on_truck * unload_sec_per_pallet
   total_time_hr = (drive_sec + unload_sec) / 3600


   if total_time_hr <= overtime_threshold_hr:
       base_cost = rate_normal * total_time_hr
   else:
       extra_hr = math.ceil(total_time_hr - overtime_threshold_hr)
       base_cost = rate_normal * overtime_threshold_hr + rate_overtime * extra_hr


   return base_cost + wet_lease_cost


def run_paired_simulation(base_tagged_routes, fr_tagged_routes, demand_pools, day_type,
                          num_simulations=1000, skipped_stores=None):
   skip_cost = 0
   if skipped_stores:
       for store in skipped_stores:
           skip_cost += skip_penalty_pak_n_save if "Pak 'n Save" in store else skip_penalty_other


   base_costs = []
   fr_costs = []


   for sim in range(num_simulations):
       today_demand = {}
       for store, pool in demand_pools.items():
           today_demand[store] = pool[np.random.randint(0, len(pool))]


       today_traffic = {
           "morning": draw_traffic_multiplier(day_type, "morning"),
           "afternoon": draw_traffic_multiplier(day_type, "afternoon"),
       }


       base_day_total = 0
       for route, shift in base_tagged_routes:
           base_day_total += simulate_route_cost(route, today_demand, today_traffic, df, shift)


       fr_day_total = skip_cost
       for route, shift in fr_tagged_routes:
           fr_day_total += simulate_route_cost(route, today_demand, today_traffic, df, shift)


       base_costs.append(base_day_total)
       fr_costs.append(fr_day_total)


   return base_costs, fr_costs


selected_weekday_routes = [
   ["New World Albany", "Four Square Hobsonville"],
   ["New World Birkenhead", "Four Square Lancaster"],
   ["New World Devonport", "New World Metro Shore City"],
   ["New World Long Bay", "Four Square Torbay"],
   ["New World Mt Albert", "New World Point Chevalier"],
   ["New World Papakura", "Four Square Botany Junction"],
   ["Pak 'n Save Albany"],
   ["Pak 'n Save Botany"],
   ["Pak 'n Save Clendon"],
   ["Pak 'n Save Glen Innes"],
   ["Pak 'n Save Highland Park"],
   ["Pak 'n Save Henderson"],
   ["Pak 'n Save Lincoln Road"],
   ["Pak 'n Save Manukau"],
   ["Pak 'n Save Ormiston"],
   ["Pak 'n Save Papakura"],
   ["Pak 'n Save Sylvia Park"],
   ["Pak 'n Save Wairau Road"],
   ["Pak 'n Save Westgate"],
   ["Four Square Onehunga", "Pak 'n Save Royal Oak"],
   ["Four Square Remuera", "New World Remuera"],
   ["Four Square Pakuranga Heights", "New World Botany"],
   ["Four Square St Heliers", "New World Eastridge"],
   ["New World Papatoetoe"],
   ["New World Southmall"],
   ["New World Victoria Park"],
   ["Pak 'n Save Mangere"],
   ["New World Browns Bay", "Four Square Fair Price Henderson"],
   ["New World Metro Queen St", "New World Milford"],
   ["Four Square Britomart", "New World Howick"],
   ["New World Hobsonville", "Four Square Ellerslie"],
   ["Four Square Eden Terrace", "Pak 'n Save Mt Albert"],
   ["New World Ormiston", "Four Square Cockle Bay"],
   ["New World Stonefields"],
   ["New World Green Bay"],
   ["New World New Lynn"],
   ["Four Square Glen Eden"],
   ["New World Mt Roskill"],
   ["New World Newmarket"],
]


selected_saturday_routes = [
   ["New World Devonport", "New World Metro Shore City", "New World Milford", "Pak 'n Save Wairau Road"],
   ["New World Victoria Park", "New World Metro Queen St", "Four Square Britomart", "Four Square Eden Terrace", "New World Newmarket", "New World Remuera"],
   ["Pak 'n Save Glen Innes", "Four Square St Heliers", "New World Eastridge", "Four Square Remuera"],
   ["New World Albany", "Pak 'n Save Albany"],
   ["New World Birkenhead", "Four Square Lancaster"],
   ["Pak 'n Save Mt Albert", "New World Mt Albert", "New World Mt Roskill"],
   ["Pak 'n Save Lincoln Road", "New World Point Chevalier"],
   ["Four Square Ellerslie", "New World Southmall"],
   ["Pak 'n Save Sylvia Park", "New World Howick"],
   ["New World Papatoetoe", "New World Stonefields"],
   ["Four Square Botany Junction", "Pak 'n Save Manukau"],
   ["Pak 'n Save Clendon", "New World Ormiston"],
   ["Pak 'n Save Highland Park", "Pak 'n Save Ormiston"],
   ["Pak 'n Save Papakura", "New World Papakura"],
   ["New World Botany", "Pak 'n Save Botany", "Four Square Pakuranga Heights"],
   ["New World Browns Bay", "Four Square Torbay", "New World Long Bay"],
   ["New World Green Bay", "New World New Lynn", "Four Square Glen Eden"],
   ["New World Hobsonville", "Four Square Hobsonville", "Pak 'n Save Westgate"],
   ["Pak 'n Save Henderson", "Four Square Fair Price Henderson"],
   ["Pak 'n Save Mangere", "Four Square Onehunga", "Pak 'n Save Royal Oak"],
]


fuel_reduction_weekday_routes = [
   ["New World Browns Bay", "Four Square Torbay"],
   ["New World Point Chevalier", "New World Mt Albert"],
   ["Pak 'n Save Albany"],
   ["Pak 'n Save Botany"],
   ["Pak 'n Save Clendon"],
   ["Pak 'n Save Glen Innes"],
   ["Pak 'n Save Highland Park"],
   ["Pak 'n Save Henderson"],
   ["Pak 'n Save Lincoln Road"],
   ["Pak 'n Save Manukau"],
   ["Pak 'n Save Ormiston"],
   ["Pak 'n Save Papakura"],
   ["Pak 'n Save Royal Oak", "Four Square Onehunga"],
   ["Pak 'n Save Sylvia Park"],
   ["Pak 'n Save Wairau Road"],
   ["Pak 'n Save Westgate"],
   ["Four Square Cockle Bay", "New World Howick"],
   ["New World Papatoetoe"],
   ["New World Southmall"],
   ["New World Victoria Park"],
   ["Pak 'n Save Mangere"],
   ["New World Metro Queen St", "Four Square Britomart"],
   ["Four Square Ellerslie", "Four Square Remuera", "Four Square Pakuranga Heights"],
   ["Four Square St Heliers", "Four Square Fair Price Henderson"],
   ["Four Square Eden Terrace", "Pak 'n Save Mt Albert"],
   ["Four Square Hobsonville", "Four Square Lancaster", "New World Metro Shore City"],
   ["New World Stonefields"],
   ["New World Green Bay"],
   ["New World New Lynn"],
   ["Four Square Glen Eden"],
   ["New World Mt Roskill"],
   ["New World Newmarket"],
   ["Four Square Botany Junction"],
]


fuel_reduction_saturday_routes = selected_saturday_routes


fuel_reduction_skipped_stores = [
   "New World Albany", "New World Birkenhead", "New World Devonport", "New World Long Bay",
   "New World Papakura", "New World Remuera", "New World Botany", "New World Eastridge",
   "New World Milford", "New World Hobsonville", "New World Ormiston",
]


tagged_weekday_routes = assign_shifts(selected_weekday_routes, weekday_pools, df)
tagged_saturday_routes = assign_shifts(selected_saturday_routes, saturday_pools, df)
tagged_fr_weekday_routes = assign_shifts(fuel_reduction_weekday_routes, weekday_pools, df)
tagged_fr_saturday_routes = tagged_saturday_routes


base_weekday_costs, fr_weekday_costs = run_paired_simulation(
   tagged_weekday_routes, tagged_fr_weekday_routes, weekday_pools, "weekday",
   skipped_stores=fuel_reduction_skipped_stores
)
base_saturday_costs, fr_saturday_costs = run_paired_simulation(
   tagged_saturday_routes, tagged_fr_saturday_routes, saturday_pools, "saturday"
)


daily_diffs = np.array(base_weekday_costs) - np.array(fr_weekday_costs)
saturday_diffs = np.array(base_saturday_costs) - np.array(fr_saturday_costs)


print("--- BASE CASE: WEEKDAY ---")
print(f"Mean cost: ${np.mean(base_weekday_costs):,.2f}")
print(f"95th percentile cost: ${np.percentile(base_weekday_costs, 95):,.2f}")


print("\n--- BASE CASE: SATURDAY ---")
print(f"Mean cost: ${np.mean(base_saturday_costs):,.2f}")
print(f"95th percentile cost: ${np.percentile(base_saturday_costs, 95):,.2f}")


print("\n--- FUEL REDUCTION: WEEKDAY ---")
print(f"Mean cost: ${np.mean(fr_weekday_costs):,.2f}")
print(f"95th percentile cost: ${np.percentile(fr_weekday_costs, 95):,.2f}")


print("\n--- FUEL REDUCTION: SATURDAY ---")
print(f"Mean cost: ${np.mean(fr_saturday_costs):,.2f}")
print(f"95th percentile cost: ${np.percentile(fr_saturday_costs, 95):,.2f}")


print("\n--- PAIRED WEEKDAY COMPARISON ---")
print(f"Mean daily saving: ${daily_diffs.mean():,.2f}")
se = daily_diffs.std(ddof=1) / np.sqrt(len(daily_diffs))
print(f"95% CI on saving: (${daily_diffs.mean() - 1.96*se:,.2f}, ${daily_diffs.mean() + 1.96*se:,.2f})")


print("\n--- PAIRED SATURDAY COMPARISON ---")
print(f"Mean daily saving: ${saturday_diffs.mean():,.2f}")
sat_se = saturday_diffs.std(ddof=1) / np.sqrt(len(saturday_diffs))
print(f"95% CI on saving: (${saturday_diffs.mean() - 1.96*sat_se:,.2f}, ${saturday_diffs.mean() + 1.96*sat_se:,.2f})")


import matplotlib.pyplot as plt


weekday_mean = np.mean(base_weekday_costs)
weekday_p95 = np.percentile(base_weekday_costs, 95)
weekday_fr_mean = np.mean(fr_weekday_costs)
weekday_fr_p95 = np.percentile(fr_weekday_costs, 95)


saturday_mean = np.mean(base_saturday_costs)
saturday_p95 = np.percentile(base_saturday_costs, 95)
saturday_fr_mean = np.mean(fr_saturday_costs)
saturday_fr_p95 = np.percentile(fr_saturday_costs, 95)


hist_color = 'skyblue'


fig, axes = plt.subplots(2, 2, figsize=(14, 10))


# Top-left: Weekday base
axes[0, 0].hist(base_weekday_costs, bins=30, color=hist_color, edgecolor='black', alpha=0.7)
axes[0, 0].axvline(weekday_mean, color='red', linestyle='--', linewidth=2, label=f'Mean: ${weekday_mean:,.0f}')
axes[0, 0].axvline(weekday_p95, color='darkred', linestyle=':', linewidth=2, label=f'95th %ile: ${weekday_p95:,.0f}')
axes[0, 0].set_title('Weekday - Base Case')
axes[0, 0].set_xlabel('Daily Operating Cost ($)')
axes[0, 0].set_ylabel('Frequency (Simulated Days)')
axes[0, 0].legend()


# Top-right: Weekday fuel reduction
axes[0, 1].hist(fr_weekday_costs, bins=30, color=hist_color, edgecolor='black', alpha=0.7)
axes[0, 1].axvline(weekday_fr_mean, color='red', linestyle='--', linewidth=2, label=f'Mean: ${weekday_fr_mean:,.0f}')
axes[0, 1].axvline(weekday_fr_p95, color='darkred', linestyle=':', linewidth=2, label=f'95th %ile: ${weekday_fr_p95:,.0f}')
axes[0, 1].set_title('Weekday - Fuel Reduction')
axes[0, 1].set_xlabel('Daily Operating Cost ($)')
axes[0, 1].set_ylabel('Frequency (Simulated Days)')
axes[0, 1].legend()


# Bottom-left: Saturday base
axes[1, 0].hist(base_saturday_costs, bins=30, color=hist_color, edgecolor='black', alpha=0.7)
axes[1, 0].axvline(saturday_mean, color='red', linestyle='--', linewidth=2, label=f'Mean: ${saturday_mean:,.0f}')
axes[1, 0].axvline(saturday_p95, color='darkred', linestyle=':', linewidth=2, label=f'95th %ile: ${saturday_p95:,.0f}')
axes[1, 0].set_title('Saturday - Base Case')
axes[1, 0].set_xlabel('Daily Operating Cost ($)')
axes[1, 0].set_ylabel('Frequency (Simulated Days)')
axes[1, 0].legend()


# Bottom-right: Saturday fuel reduction
axes[1, 1].hist(fr_saturday_costs, bins=30, color=hist_color, edgecolor='black', alpha=0.7)
axes[1, 1].axvline(saturday_fr_mean, color='red', linestyle='--', linewidth=2, label=f'Mean: ${saturday_fr_mean:,.0f}')
axes[1, 1].axvline(saturday_fr_p95, color='darkred', linestyle=':', linewidth=2, label=f'95th %ile: ${saturday_fr_p95:,.0f}')
axes[1, 1].set_title('Saturday - Fuel Reduction')
axes[1, 1].set_xlabel('Daily Operating Cost ($)')
axes[1, 1].set_ylabel('Frequency (Simulated Days)')
axes[1, 1].legend()


plt.tight_layout()
plt.savefig('Simulation_Cost_Full_Comparison.png', dpi=150)
print("\nSaved plot to 'Simulation_Cost_Full_Comparison.png'")
