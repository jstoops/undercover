/** The text on a page whose contrast is below what WCAG AA asks for. */
export function faintText() {
  type Color = [number, number, number, number];
  const canvas = document.createElement("canvas").getContext("2d", {
    willReadFrequently: true,
  });
  if (!canvas) throw new Error("no canvas");
  const read = (color: string): Color => {
    canvas.clearRect(0, 0, 1, 1);
    canvas.fillStyle = color;
    canvas.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data;
    return [r, g, b, a / 255];
  };
  const over = (top: Color, under: Color) =>
    top.map((part, i) =>
      i === 3 ? 1 : part * top[3] + under[i] * (1 - top[3]),
    ) as Color;
  const behind = (element: Element | null): Color => {
    if (!element) return [255, 255, 255, 1];
    const color = read(getComputedStyle(element).backgroundColor);
    return color[3] === 1 ? color : over(color, behind(element.parentElement));
  };
  const light = (color: Color) => {
    const [r, g, b] = color.map((part) => {
      const share = part / 255;
      return share <= 0.04045
        ? share / 12.92
        : ((share + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const faint: string[] = [];
  for (const element of document.querySelectorAll("body *")) {
    const words = [...element.childNodes]
      .filter(({ nodeType }) => nodeType === Node.TEXT_NODE)
      .map(({ textContent }) => textContent?.trim())
      .join("");
    if (!words || element.closest("svg, :disabled, option")) continue;
    const style = getComputedStyle(element);
    const back = behind(element);
    const [dim, bright] = [
      light(over(read(style.color), back)),
      light(back),
    ].sort((a, b) => a - b);
    const size = parseFloat(style.fontSize);
    const large =
      size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    const contrast = (bright + 0.05) / (dim + 0.05);
    if (contrast < (large ? 3 : 4.5))
      faint.push(
        `${element.className} "${words.slice(0, 30)}" ${contrast.toFixed(2)}`,
      );
  }
  return faint;
}
