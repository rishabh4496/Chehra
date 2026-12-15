# Stage 08 online fixture sourcing

Screened publisher records on 2026-12-15 for local face-landmark, pose and rejection QA. No person was identified. No face data was downloaded or added to the repository.

| Candidate | Publisher evidence | Decision |
| --- | --- | --- |
| HSRD-100 | [Dataset card](https://huggingface.co/datasets/digitalrealitylab/HSRD-100), [publisher consent and intended use](https://huggingface.co/blog/IvoDRL/hsrd-100), [model release statement](https://www.digitalrealitylab.com/) | Best candidate for genuine multiview stills. The provider reports informed consent and CC BY 4.0 publication. The use scope excludes biometric identification and surveillance. Restrict any QA to landmark, geometry and human-reviewed capture checks. |
| Digidow Face Angle | [JKU dataset and conditions](https://www.digidow.eu/experiments/face-angle-dataset/) | Promising motion coverage. Access requires a signed research agreement. Chehra's project use is unconfirmed. |
| BIWI Kinect Head Pose | [ETH dataset](https://vision.ee.ethz.ch/datsets.html), [distributed use terms](https://huggingface.co/datasets/ETHZurich/biwi_kinect_head_pose) | Ground-truth yaw and pitch are relevant. The published terms limit use to noncommercial purposes. Excluded under the project's procurement requirements. |
| Multiface | [Publisher release](https://github.com/facebookresearch/multiface#license) | Multi-camera images and head pose are available under CC BY-NC 4.0. Excluded under the project's procurement requirements. |

## Candidate artifact

[HSR0015-Body-009-Photos.zip](https://huggingface.co/datasets/digitalrealitylab/HSRD-100/blob/main/data/HSR0015/HSR0015-Body-009/source/HSR0015-Body-009-Photos.zip) is listed as 1.04 GB. The listing reports SHA-256 `d79373d122ad87c7d332783b7ac933892b9c879d7ee9b6319847b68f5e6d41d4`. This is the publisher's digest. Local bytes and usable face resolution are unverified. Raw photographs are preferable to the rendered cover for acceptance. If used, preserve the original bytes and attribute the dataset to Digital Reality Lab under CC BY 4.0.

The local Hugging Face endpoint probe failed with curl exit 6 because the host could not resolve the domain. HSRD-100 provides synchronized stills. A sequence of those stills would not supply genuine motion evidence. We also have no verified mapping from the selected camera captures to this test's yaw labels.

## Gate

Stage 08 remains BLOCKED. The prior signed-model no-face smoke is valid. Authorized inputs with independently labeled views, a real clip and a human-reviewed mixed-subject case are still needed to reproduce the open review findings. A suitable capture set is one consenting adult with a frontal still, approximately ±30° and ±60° stills and a slow turning clip. Include a second consenting adult in a separate capture for the mixed-subject check. Keep the consent record and originals outside Git.

No dependency, model, fixture or stage change follows from this sourcing audit.
