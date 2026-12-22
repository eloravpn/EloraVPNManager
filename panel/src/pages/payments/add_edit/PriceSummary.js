import { Box, Divider, Paper, Stack, Typography } from '@mui/material';
import { separateNum } from 'utils';

/** The rows of `calculateDiscounts`, so every form shows a price the same way. */
const PriceSummary = ({ breakdown }) => (
  <Paper variant="outlined" sx={{ p: 1.5, bgcolor: 'background.default' }}>
    <Stack spacing={0.5}>
      {[
        ['Price', breakdown.grossTotal],
        ['Service discount', -breakdown.serviceDiscount],
        ['Fixed discount', -breakdown.fixedDiscount],
        [`Discount of ${breakdown.discountPercent}%`, -breakdown.percentDiscountAmount]
      ]
        .filter(([, value], index) => index === 0 || value)
        .map(([label, value]) => (
          <Box key={label} display="flex" justifyContent="space-between">
            <Typography variant="body2" color="text.secondary">
              {label}
            </Typography>
            <Typography variant="body2" color={value < 0 ? 'success.main' : undefined}>
              {separateNum(value)}
            </Typography>
          </Box>
        ))}
      <Divider />
      <Box display="flex" justifyContent="space-between">
        <Typography variant="subtitle2" fontWeight={700}>
          To pay
        </Typography>
        <Typography variant="subtitle2" fontWeight={700} color="primary">
          {separateNum(breakdown.finalPayable)}
        </Typography>
      </Box>
    </Stack>
  </Paper>
);

export default PriceSummary;
