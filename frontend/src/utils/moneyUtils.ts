/**
 * Chuyển đổi chuỗi tiền tệ tiếng Việt sang số nguyên VNĐ.
 * Hỗ trợ: "3500000", "3.500.000", "3,500,000", "3tr5", "3tr500", "3.5tr", "3,5tr", "50k", "3500k".
 */
export function parseVietnameseMoney(raw: string | number | null | undefined): number {
  if (typeof raw === 'number') {
    return Number.isFinite(raw) ? Math.round(raw) : NaN
  }
  if (!raw) return NaN

  const cleaned = raw
    .trim()
    .toLowerCase()
    .replace(/\s+/g, '')
    .replace(/(vnđ|vnd|đ)$/i, '')

  if (!cleaned) return NaN

  // Dạng "3tr5", "3tr500", "3.5tr", "3,5tr", "2triệu"
  const trMatch = cleaned.match(/^(\d+(?:[.,]\d+)?)(?:tr|triệu|trieu)(\d+)?$/)
  if (trMatch) {
    const mainVal = parseFloat(trMatch[1].replace(',', '.'))
    if (!Number.isFinite(mainVal)) return NaN
    let total = mainVal * 1_000_000
    if (trMatch[2]) {
      const subStr = trMatch[2]
      const subNum = parseInt(subStr, 10)
      if (Number.isFinite(subNum)) {
        const exp = Math.max(0, 6 - subStr.length)
        total += subNum * Math.pow(10, exp)
      }
    }
    return Math.round(total)
  }

  // Dạng "50k", "350k", "3500k", "1.5k"
  const kMatch = cleaned.match(/^(\d+(?:[.,]\d+)?)(?:k|nghin|nghìn)$/)
  if (kMatch) {
    const val = parseFloat(kMatch[1].replace(',', '.'))
    return Number.isFinite(val) ? Math.round(val * 1_000) : NaN
  }

  // Dạng số có dấu phân cách hàng nghìn "3.500.000" hoặc "3,500,000"
  if (/^\d{1,3}([.,]\d{3})+$/.test(cleaned)) {
    const digits = cleaned.replace(/[.,]/g, '')
    const val = parseInt(digits, 10)
    return Number.isFinite(val) ? val : NaN
  }

  // Dạng số thuần hoặc thập phân đơn giản
  if (/^\d+(?:[.,]\d+)?$/.test(cleaned)) {
    const val = parseFloat(cleaned.replace(',', '.'))
    return Number.isFinite(val) ? Math.round(val) : NaN
  }

  return NaN
}

export function formatVnd(amount: number | null | undefined): string {
  const safe = Number.isFinite(Number(amount)) ? Math.round(Number(amount)) : 0
  return `${safe.toLocaleString('vi-VN')}đ`
}
