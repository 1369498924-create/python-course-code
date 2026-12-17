// 【模块职责】职责：每日打卡与徽章墙，展示连续天数、已获得/未解锁徽章，并提供徽章海报保存。
// 上游：首页打卡卡片、健康档案的徽章区（可带 badge 参数直接检视某枚）。
// 下游：getCheckinSummary（打卡状态与徽章）、doCheckin（写打卡表并结算徽章）、markBadgesSeen（新徽章已读）；海报用 canvas 本地生成，不占服务端。
const api = require('../../接口/接口请求.js');
const haptic = require('../../功能实现/轻震动.js');

Page({
  data: {
    summary: null,
    isLoading: true,
    checking: false,
    celebration: null,
    celebrationMore: 0,
    celebrationReview: false
  },

  // 记录从“我的徽章”点进来时要直接检视的那枚徽章 key，页面加载完再打开它的检视态。
  onLoad(options) {
    // 从「我的徽章」点进来时，直接打开这枚徽章的检视态
    this.待检视徽章 = (options && options.badge) || '';
  },

  // 每次显示都重新拉打卡汇总。
  onShow() {
    this.load();
  },

  // 拉打卡汇总：加载完先判断是要检视指定徽章，还是展示新获得的徽章动画。
  load() {
    this.setData({ isLoading: true });
    api.getCheckinSummary().then(res => {
      const d = (res && res.data) || res || {};
      const 待检视 = this.待检视徽章;
      this.待检视徽章 = '';
      this.setData({ summary: d, isLoading: false }, () => {
        if (待检视) {
          this.打开徽章检视(待检视);
        } else {
          this.展示新徽章(d);
        }
      });
    }).catch(() => {
      this.setData({ isLoading: false });
      wx.showToast({ title: '加载失败，稍后重试', icon: 'none' });
    });
  },

  // 一次获得多枚时只弹含金量最高的一枚（按解锁门槛排序），其余提示已放进徽章墙，避免连续弹好几个。
  // 方法：择优弹窗：一次解锁多枚只弹门槛最高的一枚，其余提示已进徽章墙，避免连续弹好几个。
  展示新徽章(d) {
    const 新 = ((d && d.newBadges) || []).filter(b => b && b.key);
    if (!新.length || this.data.celebration) return;
    // 一次获得多枚时，展示含金量最高的一枚，其余提示已放进徽章墙
    const 排序 = 新.slice().sort((a, b) => Number(b.target || 0) - Number(a.target || 0));
    this.setData({
      celebration: 排序[0],
      celebrationMore: Math.max(新.length - 1, 0),
      celebrationReview: false
    });
  },

  // 点徽章墙里的某枚：没获得就提示还差几天解锁，已获得就打开检视态。
  查看徽章(e) {
    const key = e && e.currentTarget && e.currentTarget.dataset && e.currentTarget.dataset.key;
    if (!key || this.data.celebration) return;
    const badges = (this.data.summary && this.data.summary.badges) || [];
    const badge = badges.find(item => item.key === key);
    if (!badge) return;
    if (!badge.earned) {
      const 剩余 = Number(badge.remaining || 0);
      wx.showToast({
        title: 剩余 > 0 ? '还差 ' + 剩余 + ' 天解锁' : '还没有获得这枚徽章',
        icon: 'none'
      });
      return;
    }
    this.打开徽章检视(key);
  },

  // 打开某枚已获得徽章的检视弹层（大图 + 条件 + 解锁时间），并给一次轻震动。
  打开徽章检视(key) {
    const badges = (this.data.summary && this.data.summary.badges) || [];
    const badge = badges.find(item => item.key === key && item.earned);
    if (!badge) return;
    haptic.light();
    this.setData({
      celebration: badge,
      celebrationMore: 0,
      celebrationReview: true
    });
  },

  // 用 canvas 画一张 600×800 的成就海报（渐变底、放射装饰、奖章、条件、解锁时间、项目名），画完转成图片存进相册；没有相册权限时弹窗引导去设置里打开。
  // 方法：本地绘图：canvas 画 600×800 成就海报（渐变底 + 放射装饰 + 奖章 + 条件 + 时间），再转图片存相册，不经过服务端。
  保存徽章海报() {
    const badge = this.data.celebration;
    if (!badge) return;
    wx.showLoading({ title: '生成海报…', mask: true });
    const ctx = wx.createCanvasContext('badgePoster', this);
    const w = 600, h = 800;
    // 背景
    const bg = ctx.createLinearGradient(0, 0, w, h);
    bg.addColorStop(0, '#0f3724');
    bg.addColorStop(0.55, '#1d5838');
    bg.addColorStop(1, '#4a7a56');
    ctx.setFillStyle(bg);
    ctx.fillRect(0, 0, w, h);
    ctx.setFillStyle('rgba(240, 205, 125, 0.16)');
    ctx.beginPath();
    ctx.arc(520, 70, 160, 0, Math.PI * 2);
    ctx.fill();
    ctx.setFillStyle('rgba(255, 255, 255, 0.05)');
    ctx.beginPath();
    ctx.arc(70, 690, 180, 0, Math.PI * 2);
    ctx.fill();

    // 外圈装饰
    ctx.setStrokeStyle('rgba(240, 205, 125, 0.48)');
    ctx.setLineWidth(2);
    for (let i = 0; i < 12; i++) {
      const angle = (Math.PI / 6) * i;
      ctx.beginPath();
      ctx.moveTo(300 + Math.cos(angle) * 150, 300 + Math.sin(angle) * 150);
      ctx.lineTo(300 + Math.cos(angle) * 185, 300 + Math.sin(angle) * 185);
      ctx.stroke();
    }
    // 奖章
    ctx.setFillStyle('#f7e9bd');
    ctx.beginPath();
    ctx.arc(300, 300, 128, 0, Math.PI * 2);
    ctx.fill();
    const inner = ctx.createLinearGradient(180, 180, 420, 420);
    inner.addColorStop(0, '#2f6d44');
    inner.addColorStop(1, '#123c29');
    ctx.setFillStyle(inner);
    ctx.beginPath();
    ctx.arc(300, 300, 112, 0, Math.PI * 2);
    ctx.fill();
    ctx.setStrokeStyle('rgba(255, 244, 204, 0.6)');
    ctx.setLineWidth(3);
    ctx.beginPath();
    ctx.arc(300, 300, 96, 0, Math.PI * 2);
    ctx.stroke();
    ctx.setFillStyle('#fff7d9');
    ctx.setFontSize(78);
    ctx.setTextAlign('center');
    ctx.setTextBaseline('middle');
    ctx.fillText(badge.icon || '★', 300, 286);
    ctx.setFontSize(18);
    ctx.setFillStyle('rgba(255, 244, 204, 0.78)');
    ctx.fillText('CAMPUS CHECK-IN', 300, 355);

    // 文案
    ctx.setTextAlign('center');
    ctx.setTextBaseline('alphabetic');
    ctx.setFillStyle('#f6e6b0');
    ctx.setFontSize(18);
    ctx.fillText(this.data.celebrationReview ? 'ACHIEVEMENT ARCHIVE' : 'ACHIEVEMENT UNLOCKED', 300, 478);
    ctx.setFillStyle('#fffdf2');
    ctx.setFontSize(40);
    ctx.fillText(badge.name || '营养徽章', 300, 532);
    ctx.setFillStyle('rgba(244, 248, 236, 0.82)');
    ctx.setFontSize(22);
    ctx.fillText((badge.condition || '').slice(0, 22), 300, 578);
    ctx.setFillStyle('rgba(255, 244, 204, 0.66)');
    ctx.setFontSize(19);
    const date = badge.earnedAt ? badge.earnedAt + ' 解锁' : '已永久收藏';
    ctx.fillText(date, 300, 624);

    // 底部品牌
    ctx.setStrokeStyle('rgba(255, 244, 204, 0.22)');
    ctx.setLineWidth(1);
    ctx.beginPath();
    ctx.moveTo(150, 688);
    ctx.lineTo(450, 688);
    ctx.stroke();
    ctx.setFillStyle('rgba(255, 253, 244, 0.9)');
    ctx.setFontSize(21);
    ctx.fillText('校园食堂营养助手', 300, 724);
    ctx.setFillStyle('rgba(240, 248, 232, 0.55)');
    ctx.setFontSize(16);
    ctx.fillText('记录每一餐 · 吃得明白也吃得轻松', 300, 754);

    ctx.draw(false, () => {
      setTimeout(() => {
        wx.canvasToTempFilePath({
          canvasId: 'badgePoster',
          x: 0, y: 0, width: w, height: h,
          destWidth: w * 2, destHeight: h * 2,
          success: res => {
            wx.hideLoading();
            wx.saveImageToPhotosAlbum({
              filePath: res.tempFilePath,
              success: () => wx.showToast({ title: '已保存到相册', icon: 'success' }),
              fail: err => {
                if (err && /auth|deny|authorize/i.test(err.errMsg || '')) {
                  wx.showModal({
                    title: '需要相册权限',
                    content: '保存海报需要允许访问相册，是否去设置里打开？',
                    success: r => { if (r.confirm) wx.openSetting(); }
                  });
                } else {
                  wx.showToast({ title: '保存失败，请重试', icon: 'none' });
                }
              }
            });
          },
          fail: () => {
            wx.hideLoading();
            wx.showToast({ title: '海报生成失败', icon: 'none' });
          }
        }, this);
      }, 300);
    });
  },

  // 关闭弹层；如果这次是新获得（不是检视旧徽章），顺便把新徽章标记为已展示，下次不再弹。
  关闭徽章展示() {
    haptic.light();
    const 是检视 = this.data.celebrationReview;
    this.setData({ celebration: null, celebrationMore: 0, celebrationReview: false });
    if (!是检视) {
      api.markBadgesSeen().catch(() => {});
    }
  },

  // 弹层遮罩上的空函数，用来吞掉 touchmove 事件，防止背景跟着滑动。
  拦截背景滚动() {},

  // 今日打卡：已打过或正在请求都直接返回；成功刷新汇总、弹新徽章、给一次成功震动并提示连续天数。
  打卡() {
    if (this.data.checking || (this.data.summary && this.data.summary.todayDone)) {
      return;
    }
    this.setData({ checking: true });
    api.doCheckin().then(res => {
      this.setData({ checking: false });
      if (res && res.ok === false) {
        wx.showToast({ title: res.message || '打卡失败', icon: 'none' });
        return;
      }
      const d = (res && res.data) || {};
      this.setData({ summary: d });
      this.展示新徽章(d);
      haptic.success();
      wx.showToast({ title: '打卡成功，连续 ' + (d.streak || 1) + ' 天', icon: 'success' });
    }).catch(() => {
      this.setData({ checking: false });
      wx.showToast({ title: '网络异常，打卡失败', icon: 'none' });
    });
  },

  // 跳到饮食预算页。
  goBudget() {
    wx.navigateTo({ url: '/页面/饮食预算/饮食预算' });
  }
});
