# Characters

Binary characters are not committed. Fetch one:

```bash
python scripts/fetch_character.py --preset cesium_man            # tiny CC-BY test rig (pipeline proof)
python scripts/fetch_character.py --url https://host/Hero.glb    # any direct .glb/.fbx/.vrm/.zip link
python scripts/fetch_character.py --from-dir /kaggle/input/my-characters --pick Regular
```

Then render with it: `python -m tms run --text "She dances." --character characters/Hero.glb`

Best looking free option: Quaternius "Universal Base Characters" (CC0, rigged .glb/.fbx). The itch.io page is a
click-through ("name your own price", $0 works), so download once by hand and upload it as a private Kaggle Dataset.
Mixamo needs an Adobe login and has no public API, so same approach. VRoid Studio exports `.vrm`, which works too.
