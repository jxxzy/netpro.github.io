import statistics
samples = [24, None, 28, 30, 22]
r = [x for x in samples if x is not None]
print('Loss:', (len(samples)-len(r))/len(samples)*100)
print('Mean:', statistics.mean(r))
print('Median:', statistics.median(r))
