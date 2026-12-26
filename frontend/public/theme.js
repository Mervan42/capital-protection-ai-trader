// Vor dem ersten Zeichnen, damit die gewählte Darstellung nicht aufblitzt.
var t = localStorage.getItem('thema')
if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t
