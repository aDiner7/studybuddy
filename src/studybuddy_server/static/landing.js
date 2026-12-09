/* Ran after landing-boot.js's three seconds (a slow first visit, iPad 2026-11-09): the boot script has dropped
   html.js, so the entrances are off. The hero then starts finished, and html.js comes back
   at the end of this file, once every section has set its state. */
var studybuddyLate=!document.documentElement.classList.contains('js');
/* The landing page (site.html): the bar that turns solid past the hero. */
(function(){
  "use strict";
  try {
  var nav=document.getElementById('nav'), hero=document.getElementById('top');
  function solid(){nav.classList.toggle('solid',window.scrollY>(hero?hero.offsetHeight-80:40));}
  window.addEventListener('scroll',solid,{passive:true});solid();

  } catch(err){
    document.documentElement.classList.remove('js');
    throw err;
  }
})();

/* The hero's phone (2026-11-24, after the launch film's chat scene): Claude's look, one chat that keeps going, and
   around the phone the cards each answer was made from. A step lights its cards, types the ask into the composer,
   sends it, shows what was read, and the reply lands; a file the reply made flies from its card into the chat.
   Only while the phone is on screen, the tab is shown and Pause is off. Motion off, or a late script: the first
   exchange and its two cards stand still, and nothing needs pausing. Transform and opacity only (motion is light). */
(function(){
  var stage=document.getElementById('ar-stage'); if(!stage)return;
  var HERO_CHAT=[
    {app:'Claude',studybuddy:1,via:'Read your Canvas through StudyBuddy',ask:'Plan my week',reply:"<b>4 things due.</b> PHY problem set 6 Wed, WRI draft 2 Thu, ECO quiz Fri. I put study time in Tuesday's gap before your lab."},
    {app:'Claude',via:"Read Monday's transcript in your Drive",ask:"I missed Monday's ECO lecture",reply:'<b>Notes are ready</b>: market structures and why MR = MC, plus 8 flashcards.',file:'ECO lecture 9 notes.pdf',meta:'Notes + 8 flashcards · PDF'},
    {app:'Claude',studybuddy:1,via:'Read your Canvas through StudyBuddy',ask:'Did anything change in my classes?',reply:'<b>2 things changed.</b> Your PHY lab moved to Thursday, and ECO posted problem set 5: 18/20.'},
    {app:'Claude',via:'Read your lectures and quizzes',ask:'Mock exam for my ECO final',reply:'<b>Your mock exam is ready.</b> 20 questions on chapters 4-7, weighted to what you missed.',file:'ECO final mock exam.pdf',meta:'20 questions · PDF'},
    {app:'Claude',via:'Read 38 new postings against your classes',ask:'Find me a data internship',reply:'<b>2 postings fit your Stats classes.</b> Northwind closes Friday. Want help with the application?'},
    {app:'Claude',via:'Tailored your resume to the posting',ask:'Yes',reply:'<b>Ready for you to send.</b> Resume tailored, form filled. You review it and press Submit.',file:'Resume · Northwind.pdf',meta:'Tailored to the posting · PDF'}];
  var swap=document.getElementById('ar-swap'), chat=document.getElementById('hc-chat'), field=document.getElementById('hc-field'),
      pause=document.getElementById('ar-pause'), cards=[].slice.call(stage.querySelectorAll('.hc-card'));
  var reduced=!window.matchMedia||matchMedia('(prefers-reduced-motion: reduce)').matches, paused=reduced;
  function esc(t){var d=document.createElement('div');d.textContent=t;return d.innerHTML;}
  function setPaused(v){paused=v;pause.setAttribute('aria-pressed',String(v));pause.lastChild.textContent=v?'Play previews':'Pause previews';hold();}
  // one running state for the script and the animations alike: Pause, off screen or a hidden tab all hold both
  var seen=true;
  function hold(){stage.classList.toggle('hc-held',paused||!seen||document.hidden);}
  pause.addEventListener('click',function(){setPaused(!paused);});
  if(reduced||studybuddyLate){pause.hidden=true;return;}
  // Reduce Motion switched on while the page is open: the chat stops where it is, and Play stays offered
  var mq=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)');
  if(mq){var calm=function(e){if(!e.matches)return;setPaused(true);
    [].forEach.call(swap.querySelectorAll('.hc-pop'),function(el){el.classList.remove('hc-pop');});}; if(mq.addEventListener)mq.addEventListener('change',calm); else if(mq.addListener)mq.addListener(calm);}
  var n=1, PH=field.textContent;
  stage.classList.add('hc-live');
  if('IntersectionObserver' in window)new IntersectionObserver(function(es){seen=es[0].isIntersecting;hold();}).observe(chat);
  document.addEventListener('visibilitychange',hold);
  // a message that has arrived drops its entrance, so no paused first frame can hide it later
  swap.addEventListener('animationend',function(e){e.target.classList.remove('hc-pop');});
  function wait(ms,then){setTimeout(function again(){if(seen&&!paused&&!document.hidden)then();else setTimeout(again,400);},ms);}
  function light(step){cards.forEach(function(c){var on=+c.dataset.step===step;c.classList.toggle('on',on);c.classList.remove('lit');});}
  function lit(step){cards.forEach(function(c){if(+c.dataset.step===step)c.classList.add('lit');});}
  // the thread moves up by what was added: start it where it was and let it glide
  function add(html,gone){
    // measured on a message that stays, so trimming old history from the top never counts as movement
    var ref=swap.lastElementChild; if(ref===gone)ref=ref&&ref.previousElementSibling;
    swap.style.transition='none'; swap.style.transform='';
    var y0=ref?ref.getBoundingClientRect().top:0, h0=swap.offsetHeight, box=document.createElement('div'); box.innerHTML=html; var el=box.lastChild;
    if(gone)swap.removeChild(gone);
    // an entrance Reduce Motion would suppress could never end, so none is given while it is on
    var still=mq&&mq.matches;
    while(box.firstChild){var c=box.firstChild;swap.appendChild(c);if(still&&c.classList)c.classList.remove('hc-pop');}
    while(swap.children.length>14&&swap.firstChild!==ref)swap.removeChild(swap.firstChild);
    var dy=ref&&ref.parentNode?y0-ref.getBoundingClientRect().top:swap.offsetHeight-h0;
    swap.style.transform='translateY('+dy+'px)';
    void swap.offsetWidth; swap.style.transition=''; swap.style.transform='';
    return el;
  }
  function type(text,done){
    var i=0; field.classList.add('typed');
    (function next(){field.textContent=text.slice(0,++i); if(i<text.length)wait(38,next); else wait(260,done);})();
  }
  // the file leaves its card and lands at the foot of the chat, where its chip then stands
  function fly(s,step,then){
    var from=cards.filter(function(c){return +c.dataset.step===step;}).pop();
    var chip='<div class="hc-att"><i>PDF</i><div><b>'+esc(s.file)+'</b><small>'+esc(s.meta)+'</small></div></div>';
    if(!from||!from.offsetWidth){add(chip);then();return;}
    var box=stage.getBoundingClientRect(), a=from.getBoundingClientRect(), b=chat.getBoundingClientRect();
    var f=document.createElement('div'); f.className='hc-fly'; f.innerHTML=chip; stage.appendChild(f);
    var x0=a.left-box.left+a.width/2-f.offsetWidth/2, y0=a.top-box.top+a.height/2-f.offsetHeight/2;
    var x1=b.left-box.left+8, y1=b.bottom-box.top-f.offsetHeight-6;
    f.style.transform='translate('+x0+'px,'+y0+'px) scale(.9)';
    void f.offsetWidth; f.classList.add('go'); f.style.transform='translate('+x1+'px,'+y1+'px) scale(.86)';
    wait(620,function(){stage.removeChild(f);add(chip);then();});
  }
  function turn(){
    var step=n++%HERO_CHAT.length, s=HERO_CHAT[step];
    light(step);
    wait(500,function(){type(s.ask,function(){
      field.textContent=PH; field.classList.remove('typed');
      add('<div class="hc-me hc-pop">'+esc(s.ask)+'</div>');
      wait(350,function(){
        var dots=add('<p class="hc-via hc-pop">'+esc(s.via)+'</p><div class="hc-dots hc-pop" aria-hidden="true"><i></i><i></i><i></i></div>');
        lit(step);
        wait(1100,function(){
          add('<div class="hc-ai hc-pop">'+s.reply+'</div>',dots);
          if(s.file)wait(500,function(){fly(s,step,function(){wait(2400,turn);});}); else wait(2600,turn);
        });
      });
    });});
  }
  light(0); lit(0);
  wait(2600,turn);
})();

/* Scroll reveals: below-the-fold headings and cards ease into place as they arrive. Motion off, or no observer: nothing hides. */
(function(){
  if(!window.matchMedia||matchMedia('(prefers-reduced-motion: reduce)').matches||!('IntersectionObserver' in window))return;
  var els=[].slice.call(document.querySelectorAll('.st-stagger>span,.lx-head,.plan,.price-sec h2,.faq-side,#faq details'));
  var fold=window.innerHeight;
  els=els.filter(function(el){return el.getBoundingClientRect().top>fold;});
  els.forEach(function(el,i){el.classList.add('rv');});
  var heard=false;
  var io=new IntersectionObserver(function(es){heard=true;es.forEach(function(e){if(e.isIntersecting){e.target.classList.add('rv-in');io.unobserve(e.target);}});},{rootMargin:'0px 0px -60px 0px'});
  els.forEach(function(el){io.observe(el);});
  // the watchdog: an observer that never reported reveals everything; one that did reveals what is already on screen
  setTimeout(function(){els.forEach(function(el){if(!heard||el.getBoundingClientRect().top<window.innerHeight)el.classList.add('rv-in');});},2500);
})();

/* Highlighted phrases (2026-11-12): each draws in the first time it comes into view; no observer, drawn at once. */
(function(){
  var marks=[].slice.call(document.querySelectorAll('mark'));
  function draw(m){m.classList.add('mk-in');}
  if(!('IntersectionObserver' in window)){marks.forEach(draw);return;}
  var heard=false;
  var io=new IntersectionObserver(function(es){heard=true;es.forEach(function(e){if(e.isIntersecting){draw(e.target);io.unobserve(e.target);}});},{rootMargin:'0px 0px -15% 0px'});
  marks.forEach(function(m){io.observe(m);});
  // the watchdog, as the reveals have: an observer that never reports draws everything, so nothing waits undrawn
  setTimeout(function(){if(!heard){io.disconnect();marks.forEach(draw);}},2500);
})();

/* Every section above initialised: tell landing-boot.js to keep the animated states. */
if(studybuddyLate)document.documentElement.classList.add('js');
window.studybuddyLanding=true;

/* On a phone every FAQ answer starts closed: the opened first one is a computer's. */
if(window.matchMedia&&matchMedia('(max-width:900px)').matches)[].forEach.call(document.querySelectorAll('#faq details[open]'),function(d){d.open=false;});
