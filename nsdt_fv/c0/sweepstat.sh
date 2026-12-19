date -u
for d in ~/c0/fast/*/; do n=$(basename $d)
  if [ -f $d/summary.json ]; then python3 -c "import json,sys;s=json.load(open(sys.argv[1]));print(sys.argv[2],s['workers'],s['n_checks_this_invocation'],s['wall_s'],s['checks_per_hour'],s['categories'],'rss',round(s['peak_repl_rss_bytes']/2**30,1),'cg',round(s['peak_cgroup_mem_bytes']/2**30,1),'to',s['timeouts'],'pb',s['prefix_builds'],round(s['prefix_s']))" $d/summary.json $n
  else echo "$n running $(wc -l < $d/checks.jsonl)"; fi
done
cat ~/c0/chosen_P 2>/dev/null
