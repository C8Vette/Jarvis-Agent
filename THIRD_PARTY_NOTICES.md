# Third-party notices

Jarvis includes code and models made by other people.

## OpenUltron

`core/voice_id.py` and `core/interrupt.py` contain code or ideas adapted from OpenUltron
(https://github.com/codeWithNitish01/OpenUltron), used under the Apache License 2.0. A copy of the
licence is in `licenses/OpenUltron-LICENSE.txt`. Each file says what was changed.

The Sentinel's "Red orb" and "Red cloud" looks use OpenUltron's orb animations. The four files in
`sentinel/loops/` are unedited copies of `src/ultron/widget_orb/{idle,hearing,thinking,speaking}.webp`.
`sentinel/looks.py` tints them and removes the haze around them when they load, and the previews in
`ui/control_center/looks/` are pictures of the result. OpenUltron's own
notice follows; the parts about its humanoid look don't apply here, because Jarvis doesn't use it.

```
Ultron (Open Ultron)
Copyright 2026 Nitish (https://github.com/codeWithNitish01)

This software is a derivative work based on OpenJarvis
(https://github.com/open-jarvis/OpenJarvis), used under the Apache License,
Version 2.0. The Apache License and the original copyright notices are retained
in the LICENSE file, as required.

OpenJarvis
Copyright The OpenJarvis Authors and contributors.
Developed at Hazy Research and the Scaling Intelligence Lab, Stanford University.
Authors: Jon Saad-Falcon, Avanika Narayan, Robby Manihani, Tanvir Bhathal,
Herumb Shandilya, Hakki Orhun Akengin, Gabriel Bo, Andrew Park, Matthew Hart,
Caia Costello, Chuan Li, Christopher Re and Azalia Mirhoseini.
Paper: "OpenJarvis: Personal AI, On Personal Devices", arXiv:2605.17172.

Open Ultron is an independent project and is not affiliated with or endorsed
by the OpenJarvis authors or Stanford University.

The humanoid look (frontend/public/sentinel) is built on the "Lee Perry-Smith"
head scan by Lee Perry-Smith (Infinite Realities), licensed under Creative
Commons Attribution 3.0 (https://creativecommons.org/licenses/by/3.0/), loaded
from the three.js examples; it is reshaped into a featureless form.
three.js is (c) the three.js authors, MIT License.

Voice identification uses the WeSpeaker ResNet34 speaker model trained on
VoxCeleb (https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM),
by the WeSpeaker authors (https://github.com/wenet-e2e/wespeaker), licensed
under Creative Commons Attribution 4.0
(https://creativecommons.org/licenses/by/4.0/). It is downloaded at first run
and used unmodified.
```

## WeSpeaker voice model

Voice ID uses the WeSpeaker ResNet34 speaker model trained on VoxCeleb
(https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM), by the WeSpeaker authors
(https://github.com/wenet-e2e/wespeaker), under Creative Commons Attribution 4.0
(https://creativecommons.org/licenses/by/4.0/). It's downloaded separately and used unmodified.

## Whisper

Catching a quick "stop" uses OpenAI's Whisper `tiny.en` model
(https://github.com/openai/whisper, MIT License), through faster-whisper
(https://github.com/SYSTRAN/faster-whisper, MIT License). Both are downloaded separately.
