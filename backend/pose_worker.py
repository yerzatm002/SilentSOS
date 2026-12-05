"""Run with the Focoos Python executable. Explicit setup downloads weights;
normal monitoring loads only a cached local checkpoint, never a cloud model.
"""
import base64
from io import BytesIO
import json
import math
from pathlib import Path
import sys

MODEL='rtmo-s-coco'


def load_model(setup=False):
    import torch
    from focoos import ModelManager
    try:
        from focoos import ModelRegistry
    except ImportError:
        from focoos.model_registry.model_registry import ModelRegistry
    from focoos.ports import MODELS_DIR
    torch.set_num_threads(2)
    if setup:
        return ModelManager.get(MODEL)
    weights=Path(MODELS_DIR)/MODEL/'model_final.pth'
    if not weights.is_file():
        raise RuntimeError('RTMO weights missing. Run Setup-Pose.ps1 while online.')
    # Validate that the downloaded checkpoint can actually be read. Some SDK
    # versions log a weight-loading failure without throwing an exception.
    checkpoint=torch.load(weights,map_location='cpu',weights_only=True)
    state=checkpoint.get('model',checkpoint) if isinstance(checkpoint,dict) else checkpoint
    if not isinstance(state,dict) or not state:
        raise RuntimeError('Invalid RTMO checkpoint; rerun model setup.')
    info=ModelRegistry.get_model_info(MODEL)
    # Explicit local weight path: no remote model or remote image upload.
    info.weights_uri=str(weights.resolve())
    model=ModelManager.get(MODEL,model_info=info)
    # Explicitly verify a real weight load rather than accepting random weights.
    loaded=model.model.state_dict()
    matched=[key for key,value in state.items() if key in loaded and hasattr(value,'shape') and value.shape==loaded[key].shape]
    if len(matched)<.9*len(loaded) or not matched:
        raise RuntimeError('RTMO checkpoint does not match the installed model architecture.')
    model.model.load_state_dict(state,strict=False)
    return model


def infer(model, jpeg):
    from PIL import Image, ImageDraw
    with Image.open(BytesIO(jpeg)) as image:
        frame=image.convert('RGB')
    result=model.infer(frame,threshold=.5,annotate=False)
    rows=[]
    for d in result.detections:
        if d.keypoints is None: continue
        rows.append({'bbox':[float(v) for v in d.bbox], 'conf':float(d.conf),
                     'keypoints':[[float(v) for v in point] for point in d.keypoints]})
    # A sampled frame, not an overlay on newer video. Evidence remains unmodified.
    draw=ImageDraw.Draw(frame)
    links=((5,6),(5,7),(7,9),(6,8),(8,10),(5,11),(6,12),(11,12),(11,13),(13,15),(12,14),(14,16))
    for row in rows:
        points=row['keypoints']
        if len(points)<17: continue
        valid=lambda p: len(p)>=3 and p[2]>=.5 and all(math.isfinite(v) for v in p[:3])
        for a,b in links:
            if valid(points[a]) and valid(points[b]):
                draw.line([tuple(points[a][:2]),tuple(points[b][:2])],fill='#70e2c6',width=3)
        for point in points:
            if valid(point):
                x,y=point[:2];draw.ellipse((x-3,y-3,x+3,y+3),fill='#f7d27b')
    buf=BytesIO();frame.save(buf,format='JPEG',quality=72)
    return {'detections':rows,'preview':base64.b64encode(buf.getvalue()).decode('ascii')}


def main():
    output=sys.stdout
    sys.stdout=sys.stderr  # keep library diagnostics separate from the protocol
    def send(payload):
        output.write('POSE_JSON '+json.dumps(payload,allow_nan=False)+'\n');output.flush()
    try:
        model=load_model('--setup' in sys.argv)
        if '--setup' in sys.argv:
            from PIL import Image
            # Warm up on a generated blank frame; no claim about recognition accuracy.
            model.infer(Image.new('RGB',(320,240)),threshold=.5,annotate=False)
            del model
            model=load_model(False)
            model.infer(Image.new('RGB',(320,240)),threshold=.5,annotate=False)
            print('Focoos RTMO setup and local-checkpoint inference completed.')
            return 0
        send({'status':'ready'})
        for line in sys.stdin:
            request=json.loads(line)
            send(infer(model,base64.b64decode(request['jpeg'],validate=True)))
        return 0
    except Exception as exc:
        send({'error':str(exc) or type(exc).__name__})
        return 1

if __name__=='__main__':
    raise SystemExit(main())
