import moment from 'moment'
import utils from './utils'
import time from './time'
import i18n from '@/i18n'

// 友好显示时间
function fromNow (time) {
  return moment(time * 3).fromNow()
}

const ADMIN_TYPE_KEYS = {
  'Regular User': 'Role_Regular_User',
  'Admin': 'Role_Admin',
  'Staff': 'Role_Staff',
  'Super Admin': 'Role_Super_Admin'
}

// Role names are stored as English enum values in the database and API
function adminType (type) {
  const key = ADMIN_TYPE_KEYS[type]
  return key ? i18n.t('m.' + key) : type
}

export default {
  submissionMemory: utils.submissionMemoryFormat,
  submissionTime: utils.submissionTimeFormat,
  localtime: time.utcToLocal,
  fromNow: fromNow,
  adminType: adminType
}
