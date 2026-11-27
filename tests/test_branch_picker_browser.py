"""Offline browser regression for the branch picker and saved-branch focus.
Run with Playwright's installed Chromium, or SAL_TEST_CHROMIUM=<executable>.
Uses a MapLibre test double, not WebGL or real map tiles.
"""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

static = Path(__file__).resolve().parents[1] / 'app' / 'static'
source = (static / 'app.js').read_text(encoding='utf-8')
review = source[source.index('const brText ='):source.index('// ---------------------------------------------------------------- map: home')]
with sync_playwright() as p:
    executable = os.environ.get('SAL_TEST_CHROMIUM')
    browser = p.chromium.launch(**({'executable_path': executable} if executable else {}))
    page = browser.new_page(viewport={'width': 1200, 'height': 900})
    page.on("pageerror", lambda e: print("PAGE ERROR:", e, flush=True))
    page.on("console", lambda m: print("CONSOLE:", m.text, flush=True) if m.type == "error" else None)
    # No external requests, no user database; DOM and event wiring only.
    page.route('**/*', lambda route: route.abort())
    page.set_content('<div id="map-wrap" style="height:300px"></div>')
    page.add_style_tag(path=static / 'vendor' / 'maplibre-gl.css')
    page.add_style_tag(path=static / 'styles.css')
    page.add_script_tag(content='''
      class FakeMap {
        constructor(opts) {this.opts=opts; this.zoom=opts.zoom; this.events={}; this.container=typeof opts.container==='string'?document.getElementById(opts.container):opts.container;
          const c=document.createElement('canvas'); c.style.cssText='width:100%;height:100%;display:block';this.container.append(c);
          c.addEventListener('wheel',e=>{if(!opts.cooperativeGestures||e.ctrlKey)this.zoom+=1});
          c.addEventListener('click',()=>this.events.click?.({lngLat:{lat:32.794123,lng:35.011234}}));}
        on(event,fn){this.events[event]=fn;if(event==='load')fn();return this} addSource(){} getSource(){return {}} loaded(){return true}
        addControl(){} resize(){} stop(){} jumpTo(o){this.zoom=o.zoom;this.center=o.center;} getZoom(){return this.zoom} remove(){this.container.replaceChildren()}
      }
      class FakeMarker {setLngLat(p){this.pt=Array.isArray(p)?{lng:p[0],lat:p[1]}:p;return this} addTo(){return this} on(){return this} getLngLat(){return this.pt} remove(){} }
      const maplibregl={Map:FakeMap,Marker:FakeMarker,NavigationControl:class{}};
      const L = () => 'en'; const esc = s => String(s ?? ''); const $ = s => document.querySelector(s);
      const S = {prefs:{home:{lat:32.79,lon:35.0}}};
      let mapBase = null, mapData, mapRequestSeq = 0, all = false, drawn = false, focused = null;
      const style = {version:8,sources:{},layers:[{id:'background',type:'background',paint:{'background-color':'#ddd'}}]};
      const loadMapLib = async () => {}; const mapStyle = async () => style;
      const map = new maplibregl.Map({container:'map-wrap',style,center:[35,32.79],zoom:11});
      map.on('load',()=>map.addSource('stores',{type:'geojson',data:{type:'FeatureCollection',features:[]}}));
      const setAllBranches = b => {all=b}; const drawMapData = () => {drawn=true};
      const st = {name:'Test branch',chain:'Test',chain_id:'7290027600007',store_id:19,kind:'shop',lat:32.79,lon:35.0,precision:'town',price_status:'fresh'};
      const draft = {status:'shop',name:'',address:'',lat:null,lon:null};
      let available = true;
      const api = async path => path.startsWith('/api/stores/near') ? {home:S.prefs.home,stores:available?[{...st,lat:32.795,lon:35.01}]:[]} : {stores:[st]};
    ''' + review)
    page.wait_for_function("map.getSource('stores')")
    page.evaluate("editBranch(st,'','pending',draft); document.querySelector('[data-br-pick]').click()")
    page.wait_for_function("branchPicker?.map?.loaded()")
    assert page.locator('[data-pick-confirm]').is_disabled()
    assert page.evaluate('branchPicker.map.opts.cooperativeGestures === false')
    z = page.evaluate('branchPicker.map.getZoom()')
    canvas = page.locator('[data-picker-map] canvas')
    canvas.hover()
    page.mouse.wheel(0, -500)
    page.wait_for_function('(z)=>branchPicker.map.getZoom()>z', arg=z)
    assert page.locator('[data-pick-confirm]').is_disabled(), 'zoom must not select a point'
    canvas.click(position={'x':200,'y':160})
    assert page.locator('[data-pick-confirm]').is_enabled()
    point = page.evaluate("document.querySelector('.br-picker-dialog [role=status]').textContent")
    page.locator('[data-pick-confirm]').click()
    assert abs(float(page.locator('input[name=lat]').input_value())-float(point.split(', ')[0]))<1e-6
    assert abs(float(page.locator('input[name=lon]').input_value())-float(point.split(', ')[1]))<1e-6
    # A reviewed branch must be visible with the corrected position, not the original snapshot.
    assert page.evaluate('showReviewedBranch(st.chain_id,st.store_id)') is None
    assert page.evaluate('all && drawn && !!branchFocus && map.getZoom() === 17')
    assert page.evaluate('branchFocus.getLngLat().lat') == 32.795
    assert page.evaluate('branchFocus.getLngLat().lng') == 35.01
    page.evaluate('available=false')
    assert 'outside' in page.evaluate('showReviewedBranch(st.chain_id,st.store_id)')
    browser.close()
print('branch picker browser OK')
