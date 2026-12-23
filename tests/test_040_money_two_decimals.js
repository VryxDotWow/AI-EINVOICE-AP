// Run with: node tests/test_040_money_two_decimals.js
function formatMoney2(value){
  if(value===null||value===undefined||value==='')return '';
  const n=Number(value);
  return Number.isFinite(n)?n.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}):'';
}
function formatMoneyInput2(value){
  if(value===null||value===undefined||value==='')return '';
  const n=Number(value);
  return Number.isFinite(n)?n.toFixed(2):'';
}
const cases=[[241426,'241,426.00','241426.00'],[4,'4.00','4.00'],[0.7,'0.70','0.70'],[17.756,'17.76','17.76']];
for(const [input,display,inputValue] of cases){
  if(formatMoney2(input)!==display)throw new Error(`Display mismatch for ${input}`);
  if(formatMoneyInput2(input)!==inputValue)throw new Error(`Input mismatch for ${input}`);
}
if(formatMoney2(null)!==''||formatMoneyInput2('')!=='')throw new Error('Empty values must remain empty');
console.log('PASS: monetary display and input formatting use exactly two decimal places');
