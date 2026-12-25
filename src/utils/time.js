import moment from 'moment'

// convert utc time to localtime
function utcToLocal (utcDt, format = 'YYYY-M-D  HH:mm:ss') {
  // e.g. the last login of a user who has never logged in
  if (!utcDt) {
    return '-'
  }
  return moment.utc(utcDt).local().format(format)
}

// get duration from startTime to endTime, return like 3 days, 2 hours, one year ..
function duration (startTime, endTime) {
  let start = moment(startTime)
  let end = moment(endTime)
  let duration = moment.duration(start.diff(end, 'seconds'), 'seconds')
  if (duration.days() !== 0) {
    return duration.humanize()
  }
  return Math.abs(duration.asHours().toFixed(1)) + ' hours'
}

// 3661 -> 1:01:01
function secondFormat (seconds) {
  let m = moment.duration(seconds, 'seconds')
  let pad = n => (n < 10 ? '0' : '') + n
  return Math.floor(m.asHours()) + ':' + pad(m.minutes()) + ':' + pad(m.seconds())
}

export default {
  utcToLocal: utcToLocal,
  duration: duration,
  secondFormat: secondFormat
}
