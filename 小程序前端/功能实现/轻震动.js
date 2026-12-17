// 轻量触觉反馈：桌面模拟器会自动忽略，真机上用于确认点击/操作成功
function light() {
  try {
    wx.vibrateShort({ type: 'light', fail: () => {} });
  } catch (e) {}
}

// 中等强度震动，用于操作成功或需要确认的提示；模拟器不支持震动时静默忽略。
function success() {
  try {
    wx.vibrateShort({ type: 'medium', fail: () => {} });
  } catch (e) {}
}

module.exports = { light, success };
