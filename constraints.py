import pandas as pd
import math
from loaddata import df, stores, weekday_demand, saturday_demand, locations


#the fixed numbers for constraints
pallet_cap = 16
unload_sec_per_pallet = 18 * 60
rate_normal = 220
rate_overtime = 310
overtime_threshold_hr = 3.5


#checks one route: pallets, time, cost, feasibility
def evaluate_route(store_sequence, demand, df):
   full_route = ["Warehouse"] + store_sequence + ["Warehouse"]
   total_pallets = 0


   #sum pallets across all stores in the route
   for s in store_sequence:
       total_pallets = total_pallets + demand[s]


   #sum drive time at each stop
   drive_sec = 0
   for i in range(len(full_route) - 1):
       origin = full_route[i]
       dest = full_route[i + 1]
       drive_sec = drive_sec + df.loc[origin, dest]


   #add unload time and convert to hours
   unload_sec = total_pallets * unload_sec_per_pallet
   total_time_hr = (drive_sec + unload_sec) / 3600


   #apply cost rule: normal rate, or overtime if past the threshold
   if total_time_hr <= overtime_threshold_hr:
       cost = rate_normal * total_time_hr
   else:
       extra_hr = math.ceil(total_time_hr - overtime_threshold_hr)
       cost = rate_normal * overtime_threshold_hr + rate_overtime * extra_hr


   #check if pallets fit on the truck
   feasible = total_pallets <= pallet_cap and total_time_hr <= 5.5
   #package everything into one result and return it
   result = {
       "stores": store_sequence,
       "pallets": int(total_pallets),
       "time_hr": round(float(total_time_hr), 3),
       "cost": round(float(cost), 2),
       "feasible": bool(feasible)
   }
   return result
