import json,runpy,threading,time
import mlx.core as mx
from pathlib import Path

def mlx_samples():
    with Path(__file__).with_name("mlx.jsonl").open("a", buffering=1) as out:
        while True:
            try:
                row={k:getattr(mx,"get_"+k+"_memory")() for k in ("active","peak","cache")}
                out.write(json.dumps(dict(time=time.time(),**row))+"\n")
            except Exception as e:
                out.write(json.dumps({"error":type(e).__name__})+"\n")
                return
            time.sleep(5)
threading.Thread(target=mlx_samples,daemon=True).start()
runpy.run_module("mlx_lm.server",run_name="__main__")
