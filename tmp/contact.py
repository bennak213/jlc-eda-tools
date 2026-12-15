import fitz
from PIL import Image, ImageDraw

pdf = fitz.open('output/pdf/TPS54560DDAR-JSM-C54320988.pdf')
thumbs=[]
for i,p in enumerate(pdf):
    pix=p.get_pixmap(matrix=fitz.Matrix(0.40,0.40),alpha=False)
    thumbs.append(Image.frombytes('RGB',[pix.width,pix.height],pix.samples))
w,h=thumbs[0].size
out=Image.new('RGB',(w*5,(h+24)*6),'#eeeeee')
draw=ImageDraw.Draw(out)
for i,im in enumerate(thumbs):
    x,y=(i%5)*w,(i//5)*(h+24)
    out.paste(im,(x,y+24));draw.text((x+8,y+3),str(i+1),fill='black')
out.save('tmp/pdf-contact.png')
