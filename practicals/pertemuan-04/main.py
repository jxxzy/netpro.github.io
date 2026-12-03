import statistics
import csv
rtt = [24, 31, 22, 145, 27]
print(statistics.mean(rtt), statistics.median(rtt))
with open('rtt.csv', 'w', newline='') as f:
    csv.writer(f).writerows([[x] for x in rtt])
