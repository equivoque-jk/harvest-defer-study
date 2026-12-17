"""Render the frozen figures with an ASCII minus in Korean axis labels.
Only the string sent to the font changes. Data, axes, selection and estimation
remain those of figures_f.py."""
import figures_f as chart
from common_f import F,rows,read,check,sha
import sys
def main():
    lock=read(F/'analysis_lock.json')
    check(all(sha(p)==s for p,s in lock['sources'].items()),'frozen sources')
    text=chart.lbl
    def visible(face,x,y,s,*args,**kwargs):
        if s=='평균 단축 (step)':
            s='평균 (step)'
        if s=='단축 / 동률 / 증가':
            s='조건 수'
        return text(face,x,y,s.replace('\u2212','-'),*args,**kwargs)
    chart.lbl=visible
    folder=F/'figures';folder.mkdir(exist_ok=True)
    src=F/'prior_summary' if '--prior' in sys.argv else F
    chart.profiles(rows(src/'by_group.csv'),folder)
    if src==F:
        chart.gain_figure(rows(F/'summary.csv'),folder)
        chart.ranks(read(F/'primary.json'),folder)
if __name__=='__main__':main()
