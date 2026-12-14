// Official Google HCT tonal palettes, locally vendored with Apache-2.0 licence.
import { CorePalette } from '../vendor/material-color-utilities/palettes/core_palette.js';
import { argbFromHex, hexFromArgb } from '../vendor/material-color-utilities/utils/string_utils.js';
window.materialPalette = seed => {
 const p=CorePalette.of(argbFromHex(seed)),roles={};
 const tone=(name,palette,t)=>roles[name]=hexFromArgb(palette.tone(t));
 for(const [name,palette] of [['primary',p.a1],['secondary',p.a2],['tertiary',p.a3],['error',p.error]]){
  tone(name,palette,40);tone('on-'+name,palette,100);tone(name+'-container',palette,90);tone('on-'+name+'-container',palette,10);
 }
 for(const [name,t] of [['surface',98],['surface-dim',87],['surface-bright',98],['surface-container-lowest',100],['surface-container-low',96],['surface-container',94],['surface-container-high',92],['surface-container-highest',90],['on-surface',10],['inverse-surface',20],['inverse-on-surface',95]])tone(name,p.n1,t);
 tone('on-surface-variant',p.n2,30);tone('outline',p.n2,50);tone('outline-variant',p.n2,80);return roles;
};
window.dispatchEvent(new Event('material-you-ready'));
