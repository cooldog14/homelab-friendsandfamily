for (const word of document.querySelectorAll('.word')) {
  const depth = Number(word.dataset.depth || 26);
  const text = word.dataset.text || word.textContent.trim();
  for (let i = depth; i >= 1; i--) {
    const layer = document.createElement('span');
    layer.className = 'layer';
    layer.textContent = text;
    layer.setAttribute('aria-hidden', 'true');
    layer.style.transform = `translateZ(-${i}px)`;
    const v = Math.round(118 - (i / depth) * 66);
    layer.style.color = `rgb(${v} ${v + 3} ${v + 7})`;
    word.appendChild(layer);
  }
}
