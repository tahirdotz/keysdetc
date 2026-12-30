// Run with node --test tests/typing-exercises.test.cjs. No real typing or network.
const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const vm = require('node:vm')

function exercise(path) {
  const html = readFileSync(join(__dirname, '..', path), 'utf8')
  const elements = {}
  const document = {
    addEventListener() {},
    getElementById(id) {
      assert.ok(html.includes('id="'+id+'"'))
      return elements[id] ??= {
        children: [{},{},{}], rows: [],
        focus() { document.activeElement=this },
        replaceChildren() { this.rows=[] },
        insertRow() {
          const cells=[]
          this.rows.push(cells)
          return {insertCell() {const cell={}; cells.push(cell); return cell}}
        }
      }
    }
  }
  const window = {addEventListener(event,fn) {this[event]=fn}}
  const context = vm.createContext({document,window})
  vm.runInContext(html.split('<script>')[1].split('</script>')[0],context)
  const phrase = elements.rest.textContent
  let t=0
  function type(text, duration) {
    for (const c of text.toUpperCase()) {
      const code = c===' ' ? 'Space' : ('123'.includes(c)?'Digit':'Key')+c
      elements.sample.onkeydown({code,timeStamp:t,preventDefault(){}})
      elements.sample.onkeyup({code,timeStamp:t+duration(c)})
      t+=300
    }
  }
  return {el:elements, phrase, type, window}
}
for (const path of ['docs/v2-volunteer-preview.html','individual-keys.html']) {
  test(path+' uses two reference rounds and a separate comparison',()=>{
    const {el, phrase, type, window} = exercise(path)
    type('t',()=>500)
    el.start.onclick()
    type('t',()=>80)
    window.blur()
    assert.equal(el.state.textContent,'Paused')
    el.start.onclick()
    type(phrase.slice(1),()=>80)
    el.start.onclick()
    type(phrase,()=>120)
    assert.equal(el.keysScore.textContent,'—')
    el.start.onclick()
    // Offset A by +20 ms per press and S by the opposite total.
    // Those changes cancel within the Left Home zone.
    const countA = phrase.split('a').length-1
    type(phrase,c=>c==='A'?120:c==='S'?100-20*countA:100)
    assert.equal(el.state.textContent,'Complete')
    assert.equal(el.zonesScore.textContent,'0.0 ms')
    const expected = 20*(1+countA)/new Set(phrase.toLowerCase()).size
    assert.equal(el.keysScore.textContent,expected.toFixed(1)+' ms')
    assert.match(el.keysMath.textContent,/80.0 \+ 120.0/)
    assert.match(el.keysMath.textContent,/120.0 − 100.0/)
    el.start.onclick()
    type(phrase,()=>110)
    assert.equal(el.zonesScore.textContent,'10.0 ms')
    assert.equal(el.keysScore.textContent,'10.0 ms')
    el.clear.onclick()
    assert.equal(el.state.textContent,'Ready')
    assert.equal(el.keysScore.textContent,'—')
    assert.equal(el.zonesScore.textContent,'—')
    assert.equal(el.rest.textContent,phrase)
  })
}
