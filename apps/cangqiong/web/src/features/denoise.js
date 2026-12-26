
(function(){
  var dn = document.getElementById('denoise'), dv = document.getElementById('denoiseVal');
  if (dn) dn.addEventListener('input', function(){ if (dv) dv.textContent = Number(dn.value).toFixed(2); });
  if (dn && dv) dv.textContent = Number(dn.value).toFixed(2);
})();
