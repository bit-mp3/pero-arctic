/* A real paragraph break survives compaction, font changes and DOCX export. */
(() => {
  let seq=0;
  async function split(atEnd,source=window){
    const ed=window.editor,tools=window.writingTools,model=window.writingModel;
    if(!ed||!tools||!model)return;
    const token=++seq;
    window.splitWriter?.flush();
    const text=ed.text||'',styles=ed.realism.paragraph_styles||[];
    const index=atEnd?text.length:Math.min(text.length,Math.max(0,tools.range().a));
    const atStart=index>0&&text[index-1]==='\n';
    const current=model.lineMap(text).row(index);
    const already=atStart&&styles[current]?.page_break_before;
    const value=atStart&&!already?'':'\n';
    const target=index+value.length;
    const doc=model.revise(text,styles,value?[{a:index,b:index,value}]:[]);
    const which=doc.map.row(target);
    doc.styles[which]={...doc.styles[which],page_break_before:true};
    if(index===0&&text){
      doc.styles[1]={...doc.styles[1],...styles[0],page_break_before:true};
      doc.styles[0]={};
    }
    tools.commit(doc,target,target);
    await ed.flushCompilation();
    if(token!==seq||ed.text!==doc.text)return;
    let page=ed.totalPages-1;
    if(!atEnd||ed.images?.length||ed.tables?.length||ed.graphs?.length||ed.sketches?.length||ed.formulas?.length){
      const book=await window.documentTools.api('/api/compile-document',
        {...ed.buildCompilePayload(),writing_index:true,view_only:true,editor_response:true});
      if(token!==seq||ed.text!==doc.text)return;
      const span=book.pages?.find(([a,b])=>target>=a&&target<=b);
      if(span)page=span[2];
    }
    if(ed.activePageIdx!==page){
      ed.setPage(page);
      await ed.flushCompilation();
    }
    if(token!==seq||ed.text!==doc.text||ed.caretIndex!==target)return;
    window.splitWriter?.flush();
    tools.select(target,target,true);
    const focusEd=source.editor||ed;
    const targetInput=source.document.activeElement===focusEd.textInput?focusEd.textInput:focusEd.directInput;
    targetInput?.focus({preventScroll:true});
  }
  function add(atEnd,source){
    const host=window.PERO_EMBEDDED_WRITER?window.parent:window;
    if(host!==window)return host.manualPages?.add(atEnd,window);
    return split(atEnd,source).catch(err=>{
      const en=document.documentElement.lang==='en';
      window.alert((en?'Check the page break. ':'Проверьте разрыв страницы. ')+err.message);
    });
  }
  window.manualPages={add};
  document.getElementById('btn-add-page-split')?.addEventListener('click',()=>add(true,window));
  window.addEventListener('keydown',e=>{
    if(e.key!=='Enter'||!(e.ctrlKey||e.metaKey)||e.isComposing||e.altKey||e.shiftKey)return;
    const ed=window.editor;
    if(!ed||![ed.directInput,ed.textInput].includes(e.target))return;
    if(document.querySelector('dialog[open],.modal-backdrop:not(.hidden)'))return;
    e.preventDefault(); e.stopImmediatePropagation();
    if(!e.repeat)add(false,window);
  },true);
})();
