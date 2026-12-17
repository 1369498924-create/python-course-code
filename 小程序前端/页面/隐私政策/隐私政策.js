Page({
  data: {
    updatedAt: '2026-11-27',
    contactEmail: '136948924@qq.com'
  },

  copyContact() {
    wx.setClipboardData({
      data: this.data.contactEmail,
      success: () => wx.showToast({ title: '邮箱已复制', icon: 'none' })
    });
  }
});
