const express = require('express');
const router = express.Router();
router.post('/notify/:channel', (req, res) => res.send('ok'));
module.exports = router;
