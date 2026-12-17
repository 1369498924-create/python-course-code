// 轻量触觉反馈：桌面模拟器会自动忽略，真机上用于确认点击/操作成功
function light() {
  try {
    wx.vibrateShort({ type: 'light', fail: () => {} });
  } catch (e) {}
}

function success() {
  try {
    wx.vibrateShort({ type: 'medium', fail: () => {} });
  } catch (e) {}
}

module.exports = { light, success };
