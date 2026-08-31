import pandas as pd


#load the duration matrix and get the store list
df = pd.read_csv("FoodstuffsDurations2026.csv", index_col=0)
stores = []
for s in df.index:
   if s != "Warehouse":
       stores.append(s)


#load demand, and build two separate lookups, one for weekday and one for saturday
final_demand = pd.read_csv("FinalDemand.csv", index_col=0)
weekday_demand = {}
for store in final_demand.index:
   weekday_demand[store] = final_demand.loc[store, "Weekday"]
saturday_demand = {}
for store in final_demand.index:
   saturday_demand[store] = final_demand.loc[store, "Sat"]


#load store coordinates
locations = pd.read_csv("FoodstuffsLocations.csv", index_col="Supermarket")
