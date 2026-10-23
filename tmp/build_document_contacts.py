from pathlib import Path
from PIL import Image,ImageOps,ImageDraw
root=Path('tmp/word_submission_qa')
for doc in sorted(Path('AI_Core_2차_제출용').glob('*.docx')):
    pages=sorted((root/doc.stem).glob('page-*.png'),key=lambda p:int(p.stem.split('-')[1]))
    # Ignore stale PNGs from earlier longer documents.
    import json
    report=json.loads((root/'render-report.json').read_text(encoding='utf-8'))
    count=next(r['pages'] for r in report if r['document']==doc.name)
    pages=pages[:count]
    for start in range(0,len(pages),2):
        board=Image.new('RGB',(1600,1170),'#d9d9d9')
        draw=ImageDraw.Draw(board)
        for i,path in enumerate(pages[start:start+2]):
            img=Image.open(path).convert('RGB')
            img.thumbnail((790,1120))
            board.paste(img,(i*800+5,35))
            draw.text((i*800+10,10),f'{doc.stem[:2]} page {start+i+1}',fill='black')
        board.save(root/f'review-{doc.stem[:2]}-{start+1}.png')
