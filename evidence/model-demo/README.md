# Integer-model demo

`model-demo.flac` is 17.5 seconds of the frozen integer model playing three
patches written for this repository (electric piano, bell, bass). No archive
patch is used. The render is dry, with no normalization or effects.

It is the software model, not RTL, an FPGA or silicon, and no listening verdict
is recorded. `model-demo.json` holds the hashes; each part was also
byte-identical to the unpinned rebuilt oracle described in
`../oracle-rebuild/README.md`.

```sh
python3 tools/demo/model_demo.py --out build/demo/model-demo.wav
```
