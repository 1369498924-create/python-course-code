// 【模块职责】职责：“我的”页面，管个人资料（昵称/头像/主页壁纸）、身体数据与营养目标、打卡徽章佩戴、营养测评入口、运动与社交统计、主页访客与隐身开关。
// 上游：底部导航第 5 个 Tab；隐私与设置、健康评测、身材识别完成后返回这里看结果。
// 下游：getProfile / updateProfile / updateNickname / uploadAvatar、getDailyStats（今日目标与摄入）、getAssessments、getExerciseOverview、getSocialStats、getCheckinSummary / wearBadge、getProfileVisitors、setProfilePrivacy、getProfileWallpaper / updateProfileWallpaper / clearProfileWallpaper；身体数据表单逻辑在 功能实现/功能组件/身体数据 里，最终写用户档案表与身体数据表。
const api = require('../../接口/接口请求.js');
const haptic = require('../../功能实现/轻震动.js');
// 独立功能模块：身体数据（表单读写、目标计算、保存校验都在模块里）
const 身体数据 = require('../../功能实现/功能组件/身体数据/身体数据.js');

// 后端返回 /static/... 相对地址，拼成完整图片地址
function 图片全地址(url) {
  if (!url) return '';
  if (/^(http|https|wxfile|file):/i.test(url)) return url;
  const 根地址 = String((getApp().globalData.baseUrl || '')).replace(/\/api\/?$/, '');
  if (!根地址) return url;
  return 根地址 + (url.charAt(0) === '/' ? url : '/' + url);
}

Page({
  data: {
    // 身体数据模块
    body: 身体数据.默认表单(),
    activityOptions: 身体数据.活动选项,
    goalOptions: 身体数据.目标选项,
    dietOptions: 身体数据.饮食限制选项,
    conditionOptions: 身体数据.疾病选项,
    metabolism: { ready: false },
    currentBodyText: '',
    targetBodyText: '',
    expandedBody: false,
    goal: null,
    saving: false,

    // 个人信息
    avatar: '',
    avatarInitial: '我',
    nickname: '',
    studentId: '',
    showNickname: false,
    nicknameInput: '',
    nicknameSaving: false,
    nickKb: 0,

    // 打卡徽章
    earnedBadges: [],
    wornBadge: null,
    badgeSaving: false,

    // 每日营养目标
    dailyGoal: null,
    todayIntake: 0,
    caloriePercent: 0,

    // 营养测评
    latestAssessment: null,
    assessmentList: [],
    selectedAssessmentKey: '',
    expandedAssessmentIndex: -1,

    // 运动数据
    exercise: null,

    // 社交数据
    social: { postCount: 0, likeReceived: 0, followingCount: 0, fanCount: 0, mutualCount: 0 },

    // 我的主页访客
    incognito: false,
    privacySaving: false,
    visitorStats: { totalViews: 0, visitorCount: 0 },
    visitorList: [],
    visitorPreview: [],
    visitorModalOpen: false,
    visitorHidden: false,
    profileWallpaper: '',
    profileWallpaperUrl: '',
    wallpaperUploading: false,

    loaded: false
  },

  // 每次进页面重新拉全部档案数据，并单独刷一次主页壁纸（换壁纸后返回能立刻看到）。
  onShow() {
    this.loadAll();
    this.loadProfileWallpaper();
  },

  // 读我主页头部壁纸（优先用后端给的数据流预览，避免域名限制看不到）。
  loadProfileWallpaper() {
    api.getProfileWallpaper().then(res => {
      const data = (res && res.data) || res || {};
      this.setData({
        profileWallpaper: data.imageData || 图片全地址(data.imageUrl),
        profileWallpaperUrl: data.imageUrl || ''
      });
    }).catch(() => {});
  },

  // 换主页壁纸：选图后先本地预览，再上传拿地址并保存到档案，失败回滚。
  选择主页壁纸() {
    if (this.data.wallpaperUploading) return;
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sizeType: ['compressed'],
      sourceType: ['album', 'camera'],
      success: res => {
        const file = res.tempFiles && res.tempFiles[0];
        if (!file) return;
        this.setData({ wallpaperUploading: true, profileWallpaper: file.tempFilePath });
        api.uploadHomeThemeImage(file.tempFilePath).then(up => {
          const url = (up && (up.url || (up.data && up.data.url))) || '';
          if (!url) throw new Error('上传失败');
          return api.updateProfileWallpaper(url);
        }).then(() => {
          this.setData({ wallpaperUploading: false });
          this.loadProfileWallpaper();
          wx.showToast({ title: '主页壁纸已换好', icon: 'none' });
        }).catch(() => {
          this.setData({ wallpaperUploading: false });
          this.loadProfileWallpaper();
          wx.showToast({ title: '壁纸上传失败，请重试', icon: 'none' });
        });
      }
    });
  },

  // 清掉主页壁纸，恢复默认头部。
  清除主页壁纸() {
    api.clearProfileWallpaper().then(() => {
      this.setData({ profileWallpaper: '', profileWallpaperUrl: '' });
      wx.showToast({ title: '已恢复默认头部', icon: 'none' });
    }).catch(() => wx.showToast({ title: '恢复失败，请重试', icon: 'none' }));
  },

  // 进“隐私与设置”页。
  打开设置() {
    haptic.light();
    wx.navigateTo({ url: '/页面/隐私与设置/隐私与设置' });
  },

  // 分页把所有访客拉全（先拉第一页拿到总人数，再并发拉后面的页），任一分页失败就当空页，不影响整体。
  // 方法：先总数后并发：第一页拿 total，再按页并发补齐，单个分页失败只当空页，不影响整体。
  加载全部访客() {
    const size = 50;
    const 拉一页 = page => api.getProfileVisitors({ page, size });
    return 拉一页(1).then(first => {
      const 首页 = first || {};
      const 已有 = 首页.data || [];
      const 总人数 = Number(首页.visitorCount) || 已有.length;
      const 页数 = Math.ceil(总人数 / size);
      if (页数 <= 1 || 已有.length >= 总人数) return { ...首页, data: 已有 };
      const 后续 = [];
      for (let page = 2; page <= 页数; page += 1) {
        后续.push(拉一页(page).catch(() => ({ data: [] })));
      }
      return Promise.all(后续).then(列表 => {
        const 全部 = 已有.concat(...列表.map(x => (x && x.data) || []));
        return { ...首页, data: 全部.slice(0, 总人数) };
      });
    }).catch(() => ({ data: [] }));
  },

  // 一次性并行拉七份数据并铺开整页：档案（含身体数据）、今日摄入与营养目标、测评列表、运动总览、社交统计、打卡徽章、访客；这里同时算出今日热量完成度、最近一次测评、默认展开哪一项、只展示已获得的徽章。
  // 方法：七路并行取数：档案、今日统计、测评、运动、社交、打卡、访客一次 Promise.all，任一失败用默认值兜底，避免整页空白。
  loadAll() {
    return Promise.all([
      api.getProfile().catch(() => ({ data: {} })),
      api.getDailyStats().catch(() => null),
      api.getAssessments().catch(() => ({ data: [] })),
      api.getExerciseOverview().catch(() => null),
      api.getSocialStats().catch(() => null),
      api.getCheckinSummary().catch(() => null),
      this.加载全部访客()
    ]).then(([profileRes, dailyRes, assessRes, exRes, socialRes, checkinRes, visitorsRes]) => {
      const p = (profileRes && (profileRes.data || profileRes)) || {};
      const body = 身体数据.从档案填充(p);

      // 每日营养目标 + 今日摄入
      const daily = dailyRes ? (dailyRes.data || dailyRes) : {};
      const targets = daily.targets || null;
      const intake = daily.intake || {};
      const dailyGoal = targets ? {
        calories: targets.calories,
        protein: targets.protein,
        carbs: targets.carbs,
        fat: targets.fat,
        fiber: targets.fiber,
        sodium: targets.sodium
      } : null;
      const 摄入热量 = Number(intake.calories) || 0;
      const caloriePercent = dailyGoal ? Math.min(Math.round(摄入热量 / dailyGoal.calories * 100), 100) : 0;

      // 营养测评：取日期最新的一条作为「最近结果」
      const list = (assessRes && assessRes.data) || [];
      const 列表 = list.map(a => {
        const latest = a.latest;
        return {
          key: a.key,
          name: a.name,
          icon: a.icon,
          people: a.people,
          minutes: a.minutes || 3,
          tested: !!latest,
          score: latest ? latest.score : 0,
          level: latest ? latest.level : '',
          date: latest ? latest.date : '',
          scoreText: latest ? String(latest.score) : '—',
          statusText: latest ? `${latest.score} 分 · ${latest.level}` : '未测',
          bigTitle: latest ? `${a.name} · ${latest.level}` : `${a.name} · 尚未测评`,
          dateText: latest ? `${latest.date} 测得` : `预计 ${a.minutes || 3} 分钟`
        };
      });
      let 最近 = null;
      list.forEach(a => {
        if (!a.latest) return;
        if (!最近 || a.latest.date > 最近.date) {
          最近 = { key: a.key, name: a.name, score: a.latest.score, level: a.latest.level, date: a.latest.date };
        }
      });
      const 原选中 = this.data.selectedAssessmentKey;
      const 选中仍有效 = 列表.some(x => x.key === 原选中);
      const 默认选中 = 选中仍有效 ? 原选中 : (最近 ? 最近.key : (列表[0] ? 列表[0].key : ''));
      const 默认下标 = 列表.length ? Math.max(0, 列表.findIndex(x => x.key === 默认选中)) : -1;

      // 运动数据
      const ex = exRes ? (exRes.data || exRes) : null;
      const exercise = ex ? {
        intake: ex.intake || 0,
        burned: ex.burned || 0,
        net: ex.netCalories || 0,
        target: ex.calorieTarget || 0,
        surplus: ex.surplus || 0,
        status: ex.status || 'ok'
      } : null;

      // 社交数据
      const social = socialRes || { postCount: 0, likeReceived: 0, followingCount: 0, fanCount: 0, mutualCount: 0 };

      // 主页访客：隐身时后端只给次数/人数，名单清空；关闭后恢复完整名单
      const visitors = visitorsRes || {};
      const visitorList = (visitors.data || []).map(v => ({
        id: v.id,
        name: v.name || v.username || '同学',
        avatar: 图片全地址(v.avatarUrl),
        avatarText: (v.name || v.username || '同').slice(0, 1),
        visitCount: v.visitCount || 1,
        lastText: v.lastAt || ''
      }));

      // 打卡徽章：只展示已经获得的，主页可佩戴一枚
      const checkin = checkinRes ? (checkinRes.data || checkinRes) : {};
      const earnedBadges = (checkin.badges || [])
        .filter(b => b && b.earned)
        .map(b => ({
          key: b.key,
          name: b.name,
          icon: b.icon,
          condition: b.condition,
          theme: b.theme || 'sprout',
          earnedAt: b.earnedAt || ''
        }));
      const wornBadge = checkin.wornBadge || null;

      const nickname = p.nickname || p.username || '';
      this.setData({
        body,
        goal: 身体数据.计算目标(body),
        metabolism: p.metabolism || { ready: false },
        currentBodyText: 身体数据.文字(身体数据.身材选项, body.bodyShape),
        targetBodyText: 身体数据.文字(身体数据.目标身材选项, body.targetShape),
        avatar: p.avatarData || 图片全地址(p.avatarUrl),
        avatarInitial: nickname ? nickname.slice(0, 1) : '我',
        nickname,
        studentId: p.username || '',
        earnedBadges,
        wornBadge,
        badgeSaving: false,
        dailyGoal,
        todayIntake: 摄入热量,
        caloriePercent,
        latestAssessment: 最近,
        assessmentList: 列表,
        selectedAssessmentKey: 默认选中,
        expandedAssessmentIndex: 默认下标,
        exercise,
        social,
        incognito: !!p.profileIncognito,
        visitorStats: {
          totalViews: visitors.totalViews || 0,
          visitorCount: visitors.visitorCount || visitorList.length
        },
        visitorList,
        visitorPreview: visitorList.slice(0, 3),
        visitorModalOpen: false,
        visitorHidden: !!visitors.hidden,
        loaded: true
      });
    });
  },

  // ---------- 个人信息 ----------
  编辑昵称() {
    // 自定义 tabBar 是原生浮层，层级永远在页面之上，必须先收起来，否则会盖住输入框和保存按钮
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: true });
    this.setData({
      showNickname: true,
      nickKb: 0,
      nicknameInput: this.data.nickname || ''
    });
  },

  // 关闭改昵称弹层并恢复底部导航。
  取消昵称() {
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: false });
    this.setData({ showNickname: false, nicknameInput: '', nickKb: 0 });
  },

  // 键盘抬起时把弹层整体顶到键盘上方，避免输入框被键盘挡住
  键盘高度变化(e) {
    const h = (e && e.detail && e.detail.height) || 0;
    this.setData({ nickKb: h > 0 ? h : 0 });
  },

  // 昵称输入同步。
  输入昵称(e) {
    this.setData({ nicknameInput: e.detail.value });
  },

  // 保存昵称：不能为空、最多 20 字；成功后同步 globalData 和本地缓存的 userInfo（其它页面读昵称才不会不一致），并更新头像首字。
  保存昵称() {
    if (this.data.nicknameSaving) return;
    const nickname = String(this.data.nicknameInput || '').trim();
    if (!nickname) {
      wx.showToast({ title: '昵称不能为空', icon: 'none' });
      return;
    }
    if (nickname.length > 20) {
      wx.showToast({ title: '昵称最多 20 个字', icon: 'none' });
      return;
    }

    this.setData({ nicknameSaving: true });
    api.updateNickname(nickname).then(res => {
      const saved = (res && res.data && res.data.nickname) || nickname;
      const app = getApp();
      const oldInfo = (app.globalData && app.globalData.userInfo) ||
        wx.getStorageSync('userInfo') || {};
      const userInfo = { ...oldInfo, nickname: saved };
      if (app.globalData) app.globalData.userInfo = userInfo;
      wx.setStorageSync('userInfo', userInfo);

      this.setData({
        nickname: saved,
        avatarInitial: saved.slice(0, 1) || '我',
        showNickname: false,
        nicknameInput: '',
        nickKb: 0,
        nicknameSaving: false
      });
      const tabbar = this.getTabBar && this.getTabBar();
      if (tabbar) tabbar.setData({ hidden: false });
      haptic.success();
      wx.showToast({ title: '昵称已更新', icon: 'none' });
    }).catch(err => {
      this.setData({ nicknameSaving: false });
      wx.showToast({ title: (err && err.message) || '修改失败，请重试', icon: 'none' });
    });
  },

  // ---------- 打卡徽章 ----------
  onBadgeWearChange(e) {
    const on = !!(e.detail && e.detail.value);
    if (on) {
      const key = (this.data.wornBadge && this.data.wornBadge.key) ||
        (this.data.earnedBadges[0] && this.data.earnedBadges[0].key);
      if (key) this.佩戴徽章(key);
      return;
    }
    this.取消佩戴徽章();
  },

  // 点某一枚徽章佩戴；点已佩戴的那枚等于取消。
  选择佩戴徽章(e) {
    const key = e.currentTarget.dataset.key;
    if (!key || this.data.badgeSaving) return;
    if (this.data.wornBadge && this.data.wornBadge.key === key) {
      this.取消佩戴徽章();
      return;
    }
    this.佩戴徽章(key);
  },

  // 调接口佩戴徽章，后端返回 ok=false 时把原因提示出来。
  佩戴徽章(key) {
    if (this.data.badgeSaving) return;
    this.setData({ badgeSaving: true });
    api.wearBadge(key).then(res => {
      if (res && res.ok === false) {
        this.setData({ badgeSaving: false });
        wx.showToast({ title: res.message || '佩戴失败', icon: 'none' });
        return;
      }
      this.setData({ wornBadge: res.wornBadge || null, badgeSaving: false });
      haptic.success();
      wx.showToast({ title: res.message || '徽章已佩戴', icon: 'none' });
    }).catch(err => {
      this.setData({ badgeSaving: false });
      wx.showToast({ title: (err && err.message) || '佩戴失败，请重试', icon: 'none' });
    });
  },

  // 传空 key 取消佩戴。
  取消佩戴徽章() {
    if (this.data.badgeSaving) return;
    this.setData({ badgeSaving: true });
    api.wearBadge('').then(() => {
      this.setData({ wornBadge: null, badgeSaving: false });
      haptic.light();
      wx.showToast({ title: '已取消佩戴', icon: 'none' });
    }).catch(err => {
      this.setData({ badgeSaving: false });
      wx.showToast({ title: (err && err.message) || '设置失败，请重试', icon: 'none' });
    });
  },

  // 去打卡页，继续攒徽章。
  去打卡() {
    wx.navigateTo({ url: '/页面/营养打卡/营养打卡' });
  },

  // 带 badge 参数打卡页，直接打开这枚徽章的检视态。
  查看徽章详情() {
    const key = (this.data.wornBadge && this.data.wornBadge.key) ||
      (this.data.earnedBadges[0] && this.data.earnedBadges[0].key);
    if (!key) return;
    wx.navigateTo({ url: '/页面/营养打卡/营养打卡?badge=' + encodeURIComponent(key) });
  },

  // ---------- 主页访客 ----------
  onPrivacyChange(e) {
    this.切换隐身(e);
  },

  // 切换隐身上报后端：成功后立刻重拉全部数据（开启隐身时访客名单会当场清空），失败把开关拨回去。
  切换隐身(e) {
    if (this.data.privacySaving) return;
    const incognito = !!(e.detail && e.detail.value);
    this.setData({ incognito, privacySaving: true });
    api.setProfilePrivacy(incognito)
      .then(() => {
        this.setData({ privacySaving: false });
        haptic.light();
        // 隐身状态变化后立刻重拉访客，开启时当场清空列表
        this.loadAll();
        wx.showToast({
          title: incognito ? '已开启隐身访问' : '已关闭隐身访问',
          icon: 'none'
        });
      })
      .catch(err => {
        this.setData({ incognito: !incognito, privacySaving: false });
        wx.showToast({ title: (err && err.message) || '设置失败，请重试', icon: 'none' });
      });
  },

  // 点访客头像进他的主页。
  onVisitorTap(e) {
    this.打开访客主页(e);
  },

  // 打开访客名单弹层并收起底部导航（弹层要盖住导航）。
  打开访客列表() {
    haptic.light();
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: true });
    this.setData({ visitorModalOpen: true });
  },

  // 关闭访客弹层并恢复底部导航。
  关闭访客列表() {
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: false });
    this.setData({ visitorModalOpen: false });
  },

  // 离开页面时恢复底部导航，防止弹层没关就切走导致导航一直隐藏。
  onHide() {
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: false });
  },

  // 遮罩上的空函数，吞掉滚动事件防穿透。
  访客弹层滚动穿透() {},

  // 跳目标同学的主页。
  打开访客主页(e) {
    const id = e.currentTarget.dataset.id;
    if (!id) return;
    wx.navigateTo({ url: '/页面/同学主页/同学主页?id=' + id });
  },

  // ---------- 身体数据模块 ----------
  身体输入(e) {
    身体数据.输入(this, e);
  },

  // 身体数据模块：选性别。
  身体选性别(e) {
    身体数据.选择(this, e, 'gender');
  },

  // 身体数据模块：选活动强度（影响每日热量消耗估算）。
  身体选活动(e) {
    身体数据.选择(this, e, 'activityLevel');
  },

  // 身体数据模块：选减重/保持/增重。
  身体选目标(e) {
    身体数据.选择(this, e, 'goal');
  },

  // 身体数据模块：切换饮食限制（素食、低糖等）。
  身体切换标签(e) {
    身体数据.切换(this, e, 'dietStyle');
  },

  // 身体数据模块：切换疾病多选（影响菜单和推荐的过滤）。
  身体切换疾病(e) {
    身体数据.切换(this, e, 'conditions');
  },

  // 模板里改用英文事件名，避免个别手机端对中文事件名解析不稳定
  onBodyDietTap(e) {
    this.身体切换标签(e);
  },

  // 模板里用英文事件名转发到中文方法（疾病多选）。
  onBodyConditionTap(e) {
    this.身体切换疾病(e);
  },

  // 身材识别页负责拍照识别 + 选目标身材，回来自动刷新
  去身材识别() {
    wx.navigateTo({ url: '/页面/身材识别/身材识别' });
  },

  // 展开/收起身体数据的高级字段。
  身体切换展开() {
    this.setData({ expandedBody: !this.data.expandedBody });
  },

  // 保存身体数据：先走模块里的校验，再打包提交；成功后收起高级区并重拉全部数据（目标、代谢、推荐都会跟着变）。
  // 方法：模块化校验：表单校验与打包交给身体数据模块，页面只管提交与重拉（目标、代谢、推荐会跟着变）。
  身体保存() {
    const 提示 = 身体数据.校验(this.data.body);
    if (提示) {
      wx.showToast({ title: 提示, icon: 'none' });
      return;
    }

    this.setData({ saving: true });
    api.updateProfile(身体数据.打包提交(this.data.body)).then(() => {
      wx.showToast({ title: '已保存', icon: 'success' });
      this.setData({ saving: false, expandedBody: false });
      this.loadAll();
    }).catch(() => {
      this.setData({ saving: false });
      wx.showToast({ title: '保存失败', icon: 'none' });
    });
  },

  // ---------- 头像 ----------
  onChangeAvatar() {
    const 选图 = (filePath) => {
      if (!filePath) return;
      wx.showLoading({ title: '上传中' });
      api.uploadAvatar(filePath).then(r => {
        wx.hideLoading();
        // 先用手机本地临时文件立即显示，避免刚上传成功却因 http 图片域名看不到
        this.setData({ avatar: filePath });
        wx.showToast({ title: '头像已更新', icon: 'success' });
      }).catch(err => {
        wx.hideLoading();
        const msg = (err && err.message) || '上传失败，请检查网络';
        wx.showToast({ title: msg, icon: 'none' });
      });
    };

    // chooseImage 兼容性比 chooseMedia 更好，手机端优先使用
    if (wx.chooseImage) {
      wx.chooseImage({
        count: 1,
        sizeType: ['compressed'],
        sourceType: ['album', 'camera'],
        success: res => 选图((res.tempFilePaths || [])[0]),
        fail: err => {
          if (err && err.errMsg && err.errMsg.indexOf('cancel') < 0) {
            wx.showToast({ title: '打开相册/相机失败', icon: 'none' });
          }
        }
      });
      return;
    }

    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      sizeType: ['compressed'],
      success: res => 选图((res.tempFiles && res.tempFiles[0] && res.tempFiles[0].tempFilePath) || ''),
      fail: () => wx.showToast({ title: '打开相册/相机失败', icon: 'none' })
    });
  },

  // 换头像的别名入口。
  换头像() {
    this.onChangeAvatar();
  },

  // ---------- 跳转 ----------
  去首页() {
    wx.switchTab({ url: '/页面/营养首页/营养首页' });
  },

  // 进健康评测页。
  去测评() {
    wx.navigateTo({ url: '/页面/健康评测/健康评测' });
  },

  // 营养测评手风琴：点哪一项就只展开哪一项，再点当前项收起
  切换测评(e) {
    const 列表 = this.data.assessmentList || [];
    if (!列表.length) return;

    let index = Number(e.currentTarget.dataset.index);
    if (!Number.isInteger(index) || index < 0 || index >= 列表.length) {
      const key = e.currentTarget.dataset.key;
      index = 列表.findIndex(x => x.key === key);
    }
    if (index < 0) return;

    const 当前 = Number(this.data.expandedAssessmentIndex);
    const 展开 = 当前 === index ? -1 : index;
    this.setData({
      expandedAssessmentIndex: 展开,
      selectedAssessmentKey: 展开 >= 0 ? 列表[展开].key : ''
    });
  },

  // 开始测评（跳测评页）。
  开始单项测评() {
    this.去测评();
  },

  // 进运动消耗页。
  去运动() {
    wx.navigateTo({ url: '/页面/运动消耗/运动消耗' });
  },

  // 切到社区 Tab。
  去社区() {
    wx.switchTab({ url: '/页面/营养社区/营养社区' });
  },

  // 进饮食预算页。
  goBudget() {
    wx.navigateTo({ url: '/页面/饮食预算/饮食预算' });
  },

  // 退出登录：清本地 token 和用户信息，reLaunch 回登录页清空页面栈。
  logout() {
    wx.showModal({
      title: '提示',
      content: '确定退出登录吗？',
      success: res => {
        if (!res.confirm) return;
        wx.removeStorageSync('token');
        wx.removeStorageSync('userInfo');
        wx.reLaunch({ url: '/页面/登录/登录' });
      }
    });
  }
});
